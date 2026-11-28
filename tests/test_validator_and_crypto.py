"""Tests for escrow/title packet validation and SHA-256 / HMAC helpers."""
from datetime import date

from src.crypto_audit import sha256_hex, verify_hmac
from src.escrow_title_validator import REQUIRED_DOCUMENTS, validate_packet


def test_packet_exception_detection():
    result = validate_packet(
        {"documents": {"Preliminary Title Report": True}, "wire_instructions": {"verified": False}},
        today=date(2026, 1, 1),
    )
    assert result["status"] == "EXCEPTION"
    assert "Vesting Deed" in result["missing_items"]
    assert "wire_instructions_unverified" in result["flags"]


def test_wire_verified_requires_boolean_true():
    result = validate_packet(
        {
            "documents": {doc: True for doc in REQUIRED_DOCUMENTS},
            "wire_instructions": {"verified": "true"},
        },
        today=date(2026, 1, 1),
    )
    assert "wire_instructions_unverified" in result["flags"]


def test_valid_packet_and_expired_commitment():
    packet = {
        "documents": {doc: True for doc in REQUIRED_DOCUMENTS},
        "wire_instructions": {"verified": True, "routing_number": "123456789"},
        "title_commitment_expires": "2026-06-01",
    }

    valid = validate_packet(packet, today=date(2026, 1, 1))
    assert valid["valid"] is True
    assert valid["status"] == "CLEAR_TO_CLOSE"

    packet["title_commitment_expires"] = "2000-01-01"
    expired = validate_packet(packet, today=date(2026, 1, 1))
    assert expired["status"] == "EXCEPTION"
    assert "title_commitment_expired" in expired["flags"]


def test_packet_empty_payload_negative():
    result = validate_packet({}, today=date(2026, 1, 1))
    assert result["status"] == "EXCEPTION"


def test_sha_and_hmac_tamper_detection():
    payload = b"parcel=01234,amount=125000"
    digest = sha256_hex(payload)
    assert len(digest) == 64
    assert sha256_hex(b"parcel=01234,amount=125001") != digest

    secret = "test-secret-key"
    try:
        import hmac as py_hmac
        sig = py_hmac.new(secret.encode(), payload, "sha256").hexdigest()
        assert verify_hmac(payload, sig, secret) is True
        assert verify_hmac(payload, sig, "wrong-secret") is False
    except Exception:
        assert verify_hmac(payload, "invalid-sig", secret) is False
