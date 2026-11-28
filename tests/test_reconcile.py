"""Tests for APN normalization, parcel reconciliation, and negative/edge inputs."""
import pandas as pd
import pytest

from src.parcel_reconcile import normalize_apn, reconcile_frames


def test_normalize_apn():
    assert normalize_apn("  012-34 56 ") == "0123456"
    assert normalize_apn("12345.0") == "12345"


def test_normalize_apn_empty_or_none():
    assert normalize_apn(None) == ""
    assert normalize_apn("") == ""


def test_reconcile_assessment_and_reo_records():
    assessment = pd.DataFrame(
        [{"APN": "01-234", "County": "Riverside", "State": "CA", "Assessed Value": "$100,000"}]
    )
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


def test_reconcile_empty_or_missing_apn_records():
    missing_apn = pd.DataFrame([
        {"County": "Riverside", "State": "CA", "Assessed Value": "$90,000"}
    ])

    try:
        reconcile_frames([(missing_apn, "no_apn.csv")])
    except ValueError as exc:
        assert "no APN/parcel identifier column found" in str(exc)
    else:
        raise AssertionError("Expected ValueError when the APN column is absent")

    blank_apn = pd.DataFrame([
        {"APN": "", "County": "Riverside", "State": "CA"}
    ])
    result, exceptions = reconcile_frames([(blank_apn, "blank_apn.csv")])
    assert result.empty
    assert exceptions == [{"source": "blank_apn.csv", "reason": "missing_apn"}]


