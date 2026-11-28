"""SQLite schema and connection helpers for the REO pipeline."""
from __future__ import annotations

from contextlib import contextmanager

import os
from pathlib import Path

STATUSES = ("INTAKE", "TITLE_REVIEW", "ESCROW_OPEN", "CLEAR_TO_CLOSE", "CLOSED", "EXCEPTION")
STATUS_SQL = "'INTAKE','TITLE_REVIEW','ESCROW_OPEN','CLEAR_TO_CLOSE','CLOSED','EXCEPTION'"
DEFAULT_DB_PATH = os.getenv("DATABASE_PATH", "reo_pipeline.sqlite3")


@contextmanager
def connect(db_path: str | os.PathLike[str] | None = None):
    """Yield a row-enabled SQLite connection and always close it."""
    import sqlite3

    path = str(db_path or DEFAULT_DB_PATH)
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        # Preserve SQLite's commit-on-success and rollback-on-error behavior.
        with conn:
            yield conn
    finally:
        conn.close()


def initialize_database(db_path: str | os.PathLike[str] | None = None) -> None:
    """Create all tables and indexes. Safe to call repeatedly."""
    with connect(db_path) as conn:
        conn.executescript(f"""
        CREATE TABLE IF NOT EXISTS parcels (
            id INTEGER PRIMARY KEY,
            apn TEXT NOT NULL UNIQUE,
            attom_id TEXT,
            county TEXT,
            state TEXT,
            address TEXT,
            assessed_value REAL,
            reo_value REAL,
            value_delta REAL,
            status TEXT NOT NULL DEFAULT 'INTAKE' CHECK(status IN ({STATUS_SQL})),
            flags TEXT NOT NULL DEFAULT '[]',
            source TEXT,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY,
            parcel_id INTEGER REFERENCES parcels(id) ON DELETE SET NULL,
            legacy_id TEXT,
            transaction_date TEXT,
            description TEXT,
            amount REAL,
            currency TEXT NOT NULL DEFAULT 'USD',
            status TEXT NOT NULL DEFAULT 'INTAKE' CHECK(status IN ({STATUS_SQL})),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS escrow_title_packets (
            id INTEGER PRIMARY KEY,
            parcel_id INTEGER REFERENCES parcels(id) ON DELETE SET NULL,
            transaction_id INTEGER REFERENCES transactions(id) ON DELETE SET NULL,
            packet_json TEXT NOT NULL,
            validation_json TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ({STATUS_SQL})),
            sha256 TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY,
            event_type TEXT NOT NULL,
            entity_type TEXT NOT NULL,
            entity_id TEXT,
            details TEXT NOT NULL,
            sha256 TEXT,
            hmac_sha256 TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS document_hashes (
            id INTEGER PRIMARY KEY,
            packet_id INTEGER REFERENCES escrow_title_packets(id) ON DELETE CASCADE,
            document_name TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            hmac_sha256 TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_transactions_legacy_id
            ON transactions(legacy_id) WHERE legacy_id IS NOT NULL;
        CREATE INDEX IF NOT EXISTS idx_parcels_apn ON parcels(apn);
        CREATE INDEX IF NOT EXISTS idx_parcels_attom ON parcels(attom_id);
        CREATE INDEX IF NOT EXISTS idx_parcels_status ON parcels(status);
        CREATE INDEX IF NOT EXISTS idx_transactions_status ON transactions(status);
        CREATE INDEX IF NOT EXISTS idx_packets_status ON escrow_title_packets(status);
        CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_logs(entity_type, entity_id);
        """)


if __name__ == "__main__":
    initialize_database()
    print(f"Initialized database at {DEFAULT_DB_PATH}")
