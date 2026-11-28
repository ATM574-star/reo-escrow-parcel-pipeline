"""Tamper-evident SHA-256 and HMAC audit helpers.

HMAC is a keyed integrity check, not a digital signature or proof that a wire is legitimate.
Never store the HMAC key in source control; independently verify wire details by a trusted
out-of-band process before sending funds.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from typing import Any

from .db_schema import connect, initialize_database


def canonical_json(payload: Any) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")


def sha256_hex(payload: Any) -> str:
    raw = payload if isinstance(payload, bytes) else canonical_json(payload)
    return hashlib.sha256(raw).hexdigest()


def hmac_sha256(payload: Any, secret: str | bytes | None = None) -> str:
    key = secret or os.getenv("AUDIT_HMAC_KEY", "")
    if isinstance(key, str):
        key = key.encode("utf-8")
    if not key or key == b"replace-with-a-random-secret-before-use":
        raise ValueError("Set AUDIT_HMAC_KEY to a private random secret")
    raw = payload if isinstance(payload, bytes) else canonical_json(payload)
    return hmac.new(key, raw, hashlib.sha256).hexdigest()


def verify_hmac(payload: Any, signature: str, secret: str | bytes | None = None) -> bool:
    try:
        expected = hmac_sha256(payload, secret)
    except ValueError:
        return False
    return hmac.compare_digest(expected, signature)


def log_packet_audit(packet: dict[str, Any], db_path: str | None = None, secret: str | None = None) -> dict[str, str | None]:
    """Hash packet payload and record a best-effort audit row in SQLite."""
    digest = sha256_hex(packet)
    try:
        signature = hmac_sha256(packet, secret)
    except ValueError:
        signature = None
    initialize_database(db_path)
    with connect(db_path) as conn:
        conn.execute("""INSERT INTO audit_logs(event_type,entity_type,entity_id,details,sha256,hmac_sha256)
            VALUES('PACKET_VALIDATED','escrow_title_packet',?, ?, ?, ?)""",
            (str(packet.get("packet_id") or "unpersisted"), json.dumps({"note": "metadata hash; not proof of document authenticity"}), digest, signature))
    return {"sha256": digest, "hmac_sha256": signature}
