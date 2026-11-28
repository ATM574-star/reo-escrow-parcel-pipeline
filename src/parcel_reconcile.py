"""Normalize and reconcile parcel CSV exports from multiple county/vendor formats."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Iterable

import pandas as pd

from .db_schema import connect, initialize_database

ALIASES = {
    "apn": ("apn", "parcel_number", "parcel_id", "account_number", "tax_id", "property_id"),
    "attom_id": ("attom_id", "attomid", "attom"),
    "county": ("county", "jurisdiction", "county_name"),
    "state": ("state", "state_code", "st"),
    "address": ("address", "property_address", "situs_address", "site_address"),
    "assessed_value": ("assessed_value", "tax_assessed_value", "assessment", "total_assessment", "tax_value"),
    "reo_value": ("reo_value", "valuation", "market_value", "estimated_value", "bpo_value", "list_value"),
}


def normalize_apn(value: object) -> str:
    """Normalize parcel identifiers while retaining leading zeroes."""
    if value is None or pd.isna(value):
        return ""
    text = str(value).strip().upper()
    if text.endswith(".0") and text[:-2].isdigit():
        text = text[:-2]
    return re.sub(r"[^A-Z0-9]", "", text)


def _number(value: object) -> float | None:
    if value is None or pd.isna(value) or str(value).strip() == "":
        return None
    try:
        cleaned = re.sub(r"[$,\s]", "", str(value))
        if cleaned.startswith("(") and cleaned.endswith(")"):
            cleaned = "-" + cleaned[1:-1]
        return float(cleaned)
    except (TypeError, ValueError):
        return None


def _canonicalize(frame: pd.DataFrame, source: str) -> pd.DataFrame:
    frame = frame.copy()
    frame.columns = [str(c).strip().lower().replace(" ", "_") for c in frame.columns]
    mapped: dict[str, pd.Series] = {}
    for target, candidates in ALIASES.items():
        col = next((name for name in candidates if name in frame.columns), None)
        if col:
            mapped[target] = frame[col]
    if "apn" not in mapped:
        raise ValueError(f"{source}: no APN/parcel identifier column found")
    result = pd.DataFrame(mapped)
    result["apn"] = result["apn"].map(normalize_apn)
    for col in ("assessed_value", "reo_value"):
        if col in result:
            result[col] = result[col].map(_number)
    for col in ("attom_id", "county", "state", "address"):
        if col in result:
            result[col] = result[col].map(lambda v: None if pd.isna(v) or str(v).strip() == "" else str(v).strip())
    result["source"] = source
    return result


def reconcile_frames(frames: Iterable[tuple[pd.DataFrame, str]]) -> tuple[pd.DataFrame, list[dict[str, object]]]:
    """Merge assessment and REO valuation records by normalized APN; return clean rows and exceptions."""
    rows: dict[str, dict[str, object]] = {}
    flags: dict[str, set[str]] = {}
    exceptions: list[dict[str, object]] = []
    seen_per_source: set[tuple[str, str]] = set()
    core_fields = ("attom_id", "county", "state", "address", "assessed_value", "reo_value")
    for raw, source in frames:
        for record in _canonicalize(raw, source).to_dict(orient="records"):
            apn = str(record.get("apn") or "")
            if not apn:
                exceptions.append({"source": source, "reason": "missing_apn"})
                continue
            pair = (source, apn)
            if pair in seen_per_source:
                flags.setdefault(apn, set()).add("duplicate_source_record")
                exceptions.append({"apn": apn, "source": source, "reason": "duplicate_parcel"})
            seen_per_source.add(pair)
            current = rows.setdefault(apn, {"apn": apn, "source": source})
            for field in core_fields:
                value = record.get(field)
                if value is not None and not (isinstance(value, float) and pd.isna(value)):
                    if current.get(field) is None:
                        current[field] = value
                    elif current[field] != value:
                        flags.setdefault(apn, set()).add(f"conflicting_{field}")
            current["source"] = ",".join(sorted(set(str(current.get("source", "")).split(",") + [source])))
    clean: list[dict[str, object]] = []
    for apn, row in rows.items():
        missing = [field for field in ("county", "state", "assessed_value", "reo_value") if row.get(field) is None]
        if missing:
            flags.setdefault(apn, set()).update(f"missing_{field}" for field in missing)
        row["value_delta"] = (row["reo_value"] - row["assessed_value"] if row.get("reo_value") is not None and row.get("assessed_value") is not None else None)
        row["flags"] = sorted(flags.get(apn, set()))
        row["status"] = "EXCEPTION" if row["flags"] else "INTAKE"
        clean.append(row)
    return pd.DataFrame(clean), exceptions


def reconcile_csv_files(paths: Iterable[str | Path], db_path: str | Path | None = None) -> dict[str, object]:
    sources = [(pd.read_csv(path, dtype=str, keep_default_na=False), Path(path).name) for path in paths]
    records, exceptions = reconcile_frames(sources)
    initialize_database(db_path)
    with connect(db_path) as conn:
        for row in records.to_dict(orient="records"):
            # CSVs may not contain every canonical field, so explicitly supply
            # null values for absent columns before binding the SQL parameters.
            params = {
                "apn": row.get("apn"),
                "attom_id": row.get("attom_id"),
                "county": row.get("county"),
                "state": row.get("state"),
                "address": row.get("address"),
                "assessed_value": row.get("assessed_value"),
                "reo_value": row.get("reo_value"),
                "value_delta": row.get("value_delta"),
                "status": row.get("status"),
                "flags": json.dumps(row["flags"]),
                "source": row.get("source"),
            }
            conn.execute("""INSERT INTO parcels(apn,attom_id,county,state,address,assessed_value,reo_value,value_delta,status,flags,source)
                VALUES(:apn,:attom_id,:county,:state,:address,:assessed_value,:reo_value,:value_delta,:status,:flags,:source)
                ON CONFLICT(apn) DO UPDATE SET
                    attom_id=COALESCE(excluded.attom_id, parcels.attom_id),
                    county=COALESCE(excluded.county, parcels.county),
                    state=COALESCE(excluded.state, parcels.state),
                    address=COALESCE(excluded.address, parcels.address),
                    assessed_value=COALESCE(excluded.assessed_value, parcels.assessed_value),
                    reo_value=COALESCE(excluded.reo_value, parcels.reo_value),
                    value_delta=COALESCE(excluded.value_delta, parcels.value_delta),
                    status=excluded.status,
                    flags=excluded.flags,
                    source=COALESCE(excluded.source, parcels.source),
                    updated_at=CURRENT_TIMESTAMP""", params)
    return {"upserted": len(records), "exceptions": exceptions, "records": records.to_dict(orient="records")}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", nargs="+", help="County/vendor CSV exports to reconcile")
    parser.add_argument("--db", default=None, help="SQLite database path")
    args = parser.parse_args()
    result = reconcile_csv_files(args.csv, args.db)
    print(json.dumps({"upserted": result["upserted"], "exceptions": result["exceptions"]}, indent=2))


if __name__ == "__main__":
    main()
