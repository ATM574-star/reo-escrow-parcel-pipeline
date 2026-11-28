"""Smoke tests for Flask API endpoints and malformed input handling."""
from src.api import create_app


def test_api_endpoints(tmp_path):
    app = create_app(str(tmp_path / "api.sqlite3"))
    client = app.test_client()

    assert client.get("/api/health").status_code == 200

    response = client.post("/api/escrow/validate", json={"documents": {}})
    assert response.status_code == 200
    assert response.json["status"] == "EXCEPTION"


def test_api_invalid_json_payload(tmp_path):
    app = create_app(str(tmp_path / "invalid.sqlite3"))
    client = app.test_client()

    response = client.post(
        "/api/escrow/validate",
        data="{not valid json",
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json == {"error": "expected_json_object"}
