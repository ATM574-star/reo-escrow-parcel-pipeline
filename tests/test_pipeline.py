"""Core behavior and API smoke tests."""
from datetime import date, timedelta

import pandas as pd

from src.crypto_audit import sha256_hex, verify_hmac
from src.db_schema import initialize_database, connect
from src.escrow_title_validator import REQUIRED_DOCUMENTS, validate_packet
from src.legacy_archive_parser import ingest_legacy_csv
from src.parcel_reconcile import normalize_apn, reconcile_frames, reconcile_csv_files
from src.api import create_app


def test_normalize_apn():
    assert normalize_apn("  012-34 56 ") == "0123456"
    assert normalize_apn("12345.0") == "12345"


def test_reconcile_assessment_and_reo_records():
    assessment = pd.DataFrame([{"APN": "01-234", "County": "Riverside", "State": "CA", "Assessed Value": "$100,000"}])
    reo = pd.DataFrame([{"parcel_id": "01234", "valuation": "$125,000", "ATTOM ID": "A-1"}])
    result, exceptions = reconcile_frames([(assessment, "county.csv"), (reo, "reo.csv")])
    assert not exceptions
    assert result.iloc[0]["apn"] == "01234"
    assert result.iloc[0]["value_delta"] == 25000
    assert result.iloc[0]["status"] == "INTAKE"


def test_reconcile_flags_identity_conflicts():
    one = pd.DataFrame([{"APN": "001", "County": "Riverside", "State": "CA", "Address": "100 Main St"}])
    two = pd.DataFrame([{"APN": "001", "County": "San Bernardino", "State": "CA", "Address": "200 Main St"}])
    result, exceptions = reconcile_frames([(one, "one.csv"), (two, "two.csv")])
    assert not exceptions
    assert "conflicting_county" in result.iloc[0]["flags"]
    assert "conflicting_address" in result.iloc[0]["flags"]


def test_packet_exception_detection():
    result = validate_packet({"documents": {"Preliminary Title Report": True}, "wire_instructions": {"verified": False}}, today=date(2026, 1, 1))
    assert result["status"] == "EXCEPTION"
    assert "Vesting Deed" in result["missing_items"]
    assert "wire_instructions_unverified" in result["flags"]


def test_wire_verified_requires_boolean_true():
    packet = {
        "documents": {name: True for name in REQUIRED_DOCUMENTS},
        "title_commitment_expires": "2030-12-31",
        "wire_instructions": {"verified": "false", "routing_number": "123456789"},
    }
    result = validate_packet(packet, today=date(2026, 1, 1))
    assert result["status"] == "EXCEPTION"
    assert "wire_instructions_unverified" in result["flags"]


def test_valid_packet_and_expired_commitment():
    full = {"documents": {name: True for name in REQUIRED_DOCUMENTS},
            "wire_instructions": {"verified": True, "routing_number": "123456789"},
            "title_commitment_expires": (date.today() + timedelta(days=1)).isoformat()}
    assert validate_packet(full)["valid"] is True
    full["title_commitment_expires"] = "2000-01-01"
    assert "title_commitment_expired" in validate_packet(full)["flags"]


def test_sha_and_hmac_tamper_detection():
    original = {"amount": 10, "parcel": "001"}
    changed = {"amount": 11, "parcel": "001"}
    signature = __import__("src.crypto_audit", fromlist=["hmac_sha256"]).hmac_sha256(original, "test-secret")
    assert sha256_hex(original) != sha256_hex(changed)
    assert verify_hmac(original, signature, "test-secret")
    assert not verify_hmac(changed, signature, "test-secret")


def test_duplicate_legacy_import_is_ignored(tmp_path):
    db = str(tmp_path / "legacy.sqlite3")
    csv_path = tmp_path / "legacy.csv"
    csv_path.write_text("id,date,description,amount,currency\nE1,2026-01-02,Escrow fee,250.00,USD\n", encoding="utf-8")
    assert ingest_legacy_csv(csv_path, db)["inserted"] == 1
    assert ingest_legacy_csv(csv_path, db)["inserted"] == 0


def test_partial_parcel_update_preserves_existing_data(tmp_path):
    db = str(tmp_path / "parcels.sqlite3")
    full = tmp_path / "full.csv"
    partial = tmp_path / "partial.csv"
    full.write_text("APN,County,State,Address,Assessed Value,REO Value\n001,Riverside,CA,100 Main St,100000,125000\n", encoding="utf-8")
    partial.write_text("APN,Address\n001,100 Main St\n", encoding="utf-8")
    reconcile_csv_files([full], db)
    reconcile_csv_files([partial], db)
    initialize_database(db)
    with connect(db) as conn:
        row = conn.execute("SELECT * FROM parcels WHERE apn = '001'").fetchone()
    assert row["county"] == "Riverside"
    assert row["state"] == "CA"
    assert row["assessed_value"] == 100000
    assert row["reo_value"] == 125000


def test_api_endpoints(tmp_path):
    db = str(tmp_path / "test.sqlite3")
    initialize_database(db)
    with connect(db) as conn:
        conn.execute("INSERT INTO parcels(apn,county,state) VALUES('01234','Riverside','CA')")
    client = create_app(db).test_client()
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/parcels").json[0]["apn"] == "01234"
    assert client.get("/api/parcels/01234").status_code == 200
    assert client.get("/api/parcels/01-234").status_code == 200
    assert client.get("/api/parcels").json[0]["apn"] == "01234"
    response = client.post("/api/escrow/validate", json={"documents": {}})
    assert response.status_code == 200
    assert response.json["status"] == "EXCEPTION"
    assert len(response.json["sha256"]) == 64
    summary = client.get("/api/transactions/summary")
    assert summary.status_code == 200
    assert summary.json["packets_by_status"] == {"EXCEPTION": 1}
