"""Normalize historical bookkeeping CSV exports into transaction rows."""
from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from .db_schema import connect, initialize_database

DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%m-%d-%y", "%d-%b-%Y", "%Y%m%d", "%m-%d-%Y")


def normalize_date(value: object) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def normalize_currency(value: object) -> float | None:
    text = str(value or "").strip()
    if not text:
        return None
    negative = text.startswith("(") and text.endswith(")")
    cleaned = re.sub(r"[^0-9.\-]", "", text)
    try:
        number = round(float(cleaned), 2)
        return -abs(number) if negative else number
    except ValueError:
        return None


def normalize_legacy_row(row: dict[str, Any]) -> dict[str, Any]:
    lower = {str(k).strip().lower().replace(" ", "_"): v for k, v in row.items()}
    return {
        "legacy_id": str(lower.get("entry_id") or lower.get("id") or "").strip() or None,
        "transaction_date": normalize_date(lower.get("date") or lower.get("transaction_date")),
        "description": str(lower.get("description") or lower.get("memo") or "").strip() or None,
        "amount": normalize_currency(lower.get("amount") or lower.get("total") or lower.get("value")),
        "currency": str(lower.get("currency") or "USD").strip().upper(),
    }


def ingest_legacy_csv(path: str | Path, db_path: str | Path | None = None) -> dict[str, int]:
    initialize_database(db_path)
    inserted, skipped = 0, 0
    with Path(path).open(newline="", encoding="utf-8-sig") as handle, connect(db_path) as conn:
        for raw in csv.DictReader(handle):
            row = normalize_legacy_row(raw)
            if not row["transaction_date"] or row["amount"] is None:
                skipped += 1
                continue
            cur = conn.execute("""INSERT OR IGNORE INTO transactions
                (legacy_id, transaction_date, description, amount, currency, status)
                VALUES(:legacy_id, :transaction_date, :description, :amount, :currency, 'INTAKE')""", row)
            inserted += cur.rowcount
    return {"inserted": inserted, "skipped": skipped}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv")
    parser.add_argument("--db", default=None)
    args = parser.parse_args()
    print(json.dumps(ingest_legacy_csv(args.csv, args.db), indent=2))


if __name__ == "__main__":
    main()
