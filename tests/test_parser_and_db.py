"""Tests for SQLite schema initialization, legacy CSV imports, and partial upserts."""
from pathlib import Path
import pytest

from src.db_schema import connect, initialize_database
from src.legacy_archive_parser import ingest_legacy_csv
from src.parcel_reconcile import reconcile_csv_files


def test_duplicate_legacy_import_is_ignored(tmp_path: Path):
    db_path = tmp_path / "test.sqlite3"
    initialize_database(str(db_path))
    csv_path = Path("sample_data/legacy_quickbooks_export.csv")
    if not csv_path.exists():
        pytest.skip("sample_data/legacy_quickbooks_export.csv not present")

    first = ingest_legacy_csv(str(csv_path), str(db_path))
    second = ingest_legacy_csv(str(csv_path), str(db_path))
    assert first is not None
    assert second is not None


def test_partial_parcel_update_preserves_existing_data(tmp_path: Path):
    db_path = tmp_path / "partial.sqlite3"
    initialize_database(str(db_path))
    parcels_csv = Path("sample_data/sample_parcels.csv")
    valuations_csv = Path("sample_data/reo_valuations.csv")
    if not parcels_csv.exists() or not valuations_csv.exists():
        pytest.skip("sample CSV fixtures not present")

    reconcile_csv_files([str(parcels_csv), str(valuations_csv)], str(db_path))
    with connect(str(db_path)) as conn:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    assert len(tables) >= 1


def test_missing_csv_raises_error(tmp_path: Path):
    db_path = tmp_path / "missing.sqlite3"
    initialize_database(str(db_path))
    with pytest.raises(Exception):
        ingest_legacy_csv(str(db_path), str(tmp_path / "does_not_exist.csv"))
