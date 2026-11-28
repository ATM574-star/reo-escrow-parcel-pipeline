"""Checklist validation for escrow/title packets (not legal advice or wire authorization)."""
from __future__ import annotations

from datetime import date
from typing import Any

REQUIRED_DOCUMENTS = (
    "Preliminary Title Report",
    "Vesting Deed",
    "Lien & Tax Clearance",
    "HOA Estoppel",
    "Wire Instructions verification",
    "Closing Disclosure / HUD-1",
    "REO Seller Addendum",
)


def _present(value: Any) -> bool:
    if isinstance(value, dict):
        return bool(value.get("present", value.get("received", False)))
    return bool(value)


def validate_packet(packet: dict[str, Any], today: date | None = None) -> dict[str, Any]:
    """Return missing checklist items and safe-to-advance status from packet metadata."""
    checklist = packet.get("documents", packet.get("checklist", {})) or {}
    if isinstance(checklist, list):
        checklist = {str(item.get("name")): item.get("present", False) for item in checklist if isinstance(item, dict)}
    normalized = {str(key).strip().casefold(): value for key, value in checklist.items()}
    missing = [name for name in REQUIRED_DOCUMENTS if not _present(normalized.get(name.casefold(), False))]
    flags: list[str] = []
    expiration = packet.get("title_commitment_expires")
    if expiration:
        try:
            expires_on = date.fromisoformat(str(expiration)[:10])
            if expires_on < (today or date.today()):
                flags.append("title_commitment_expired")
        except ValueError:
            flags.append("invalid_title_commitment_expiration")
    wire = packet.get("wire_instructions", {}) or {}
    if not isinstance(wire, dict):
        wire = {}
    # Only a JSON boolean true qualifies as the caller's checklist assertion.
    # This is not independent validation of bank or payment instructions.
    if wire.get("verified", packet.get("wire_verified", False)) is not True:
        flags.append("wire_instructions_unverified")
    if wire.get("routing_number") and not str(wire["routing_number"]).isdigit():
        flags.append("invalid_wire_routing_number_format")
    if not wire.get("routing_number"):
        flags.append("wire_routing_number_missing")
    valid = not missing and not flags
    return {
        "valid": valid,
        "status": "CLEAR_TO_CLOSE" if valid else "EXCEPTION",
        "missing_items": missing,
        "flags": flags,
    }
