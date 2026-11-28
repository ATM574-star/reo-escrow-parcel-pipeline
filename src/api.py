"""Flask API for synthetic parcel and escrow packet workflow demonstrations."""
from __future__ import annotations

import json
import os

from flask import Flask, jsonify, request

from .crypto_audit import log_packet_audit
from .db_schema import connect, initialize_database
from .escrow_title_validator import validate_packet
from .parcel_reconcile import normalize_apn


def create_app(db_path: str | None = None) -> Flask:
    app = Flask(__name__)
    database = db_path or os.getenv("DATABASE_PATH", "reo_pipeline.sqlite3")
    initialize_database(database)

    @app.get("/api/health")
    def health():
        try:
            with connect(database) as conn:
                conn.execute("SELECT 1").fetchone()
            return jsonify({"status": "ok", "database": "connected"}), 200
        except Exception:
            return jsonify({"status": "error", "database": "unavailable"}), 503

    @app.get("/api/parcels")
    def parcels():
        with connect(database) as conn:
            rows = conn.execute("SELECT * FROM parcels ORDER BY apn").fetchall()
        return jsonify([dict(row) for row in rows])

    @app.get("/api/parcels/<apn>")
    def parcel_by_apn(apn: str):
        normalized_apn = normalize_apn(apn)
        with connect(database) as conn:
            row = conn.execute("SELECT * FROM parcels WHERE apn = ?", (normalized_apn,)).fetchone()
        if row is None:
            return jsonify({"error": "parcel_not_found"}), 404
        return jsonify(dict(row))

    @app.post("/api/escrow/validate")
    def escrow_validate():
        packet = request.get_json(silent=True)
        if not isinstance(packet, dict):
            return jsonify({"error": "expected_json_object"}), 400
        result = validate_packet(packet)
        audit = log_packet_audit(packet, database)
        with connect(database) as conn:
            conn.execute(
                """INSERT INTO escrow_title_packets(packet_json, validation_json, status, sha256)
                   VALUES (?, ?, ?, ?)""",
                (
                    json.dumps(packet, sort_keys=True),
                    json.dumps(result, sort_keys=True),
                    result["status"],
                    audit["sha256"],
                ),
            )
        return jsonify({**result, **audit}), 200

    @app.get("/api/transactions/summary")
    def transaction_summary():
        with connect(database) as conn:
            parcel_rows = conn.execute("SELECT status, COUNT(*) AS count FROM parcels GROUP BY status").fetchall()
            transaction_rows = conn.execute("SELECT status, COUNT(*) AS count FROM transactions GROUP BY status").fetchall()
            packet_rows = conn.execute("SELECT status, COUNT(*) AS count FROM escrow_title_packets GROUP BY status").fetchall()
        return jsonify({
            "parcels_by_status": {row["status"]: row["count"] for row in parcel_rows},
            "transactions_by_status": {row["status"]: row["count"] for row in transaction_rows},
            "packets_by_status": {row["status"]: row["count"] for row in packet_rows},
        })

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=os.getenv("FLASK_DEBUG") == "1")
