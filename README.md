# REO Escrow & Parcel Pipeline

A portfolio-ready, **synthetic-data-only** Python prototype for REO parcel reconciliation, escrow/title checklist validation, legacy ledger ETL, and tamper-evident metadata auditing. It demonstrates practical data-pipeline patterns; it is not legal, title, escrow, accounting, or wire-transfer software and must not be used to authorize a closing or payment.

## What it demonstrates

- **Parcel operations:** normalize APNs from different county/vendor exports, reconcile assessment and REO valuation data, surface duplicates/conflicts/missing values, and upsert records into SQLite.
- **Transaction lifecycle:** constrained status vocabulary (`INTAKE`, `TITLE_REVIEW`, `ESCROW_OPEN`, `CLEAR_TO_CLOSE`, `CLOSED`, `EXCEPTION`) with indexed parcel and transaction lookups.
- **Escrow/title packet checks:** verify checklist presence, commitment expiration, and wire metadata verification flags before returning a clear-to-close result.
- **Legacy ETL:** normalize common date and currency encodings in bookkeeping exports into relational transaction rows.
- **Integrity auditing:** canonical JSON SHA-256 hashes and optional HMAC-SHA-256 checks to make metadata changes detectable when the key is protected.
- **REST interface:** Flask endpoints for health, parcel lookups, packet validation, and status summaries.

All names, identifiers, values, street names, and routing numbers in `sample_data/` are fictional placeholders. The sample routing numbers are illustrative only and must never be used for payment.

## Architecture

```text
County / REO CSVs ──> APN normalization & reconciliation ──> SQLite parcels
                                                               │
Legacy ledger CSV ──> date/currency ETL ──> SQLite transactions│
                                                               ▼
Escrow/title JSON ──> checklist validation ──> status + audit hash
                                           └──> audit_logs / document_hashes
                                                               │
                                                     Flask REST API
```

## Quick start

```bash
git clone https://github.com/ATM574-star/reo-escrow-parcel-pipeline.git
cd reo-escrow-parcel-pipeline
bash setup_repo.sh
source .venv/bin/activate
pytest -q
```

Set a private HMAC key in `.env` or your process environment before signing. The API does not load `.env` automatically, so export it explicitly or use a dotenv runner:

```bash
export AUDIT_HMAC_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export DATABASE_PATH="reo_pipeline.sqlite3"
flask --app src.api run
```

Then try `GET /api/health`, `GET /api/parcels`, `GET /api/parcels/012345001`, `POST /api/escrow/validate`, and `GET /api/transactions/summary` on `http://127.0.0.1:5000`.

## CLI examples

```bash
python -m src.parcel_reconcile sample_data/sample_parcels.csv sample_data/reo_valuations.csv
python -m src.legacy_archive_parser sample_data/legacy_quickbooks_export.csv
```

Both commands use `DATABASE_PATH` when set; otherwise they use `reo_pipeline.sqlite3`. Confirm the configured path before running; generated database files are git-ignored.

## Safety and scope

- Put real client materials only under the ignored `data_private/` directory. Never commit real parcel, escrow, bank, or client information.
- The API's wire fields are checklist metadata only. `verified: true` is a caller-provided assertion, not independent bank validation. Always verify payment instructions through trusted, out-of-band channels and follow your organization's controls.
- SHA-256 detects changes only when the expected digest is trusted. HMAC requires secure key management and does not provide non-repudiation or establish document authenticity. This prototype logs packet metadata hashes; it does not hash uploaded document bytes.
- No production authentication, authorization, rate limiting, migrations, or operational controls are included. Do not expose this prototype to the public internet or use it for real closings.

## Repository layout

```text
src/       SQLite schema, parcel reconciliation, packet validator, ETL, audit, Flask API
tests/     pytest unit and API tests
sample_data/ synthetic public fixtures only
```

## Resume-friendly summary

**REO Escrow & Parcel Reconciliation Pipeline (Python, Pandas, SQLite, Flask)** — Built a synthetic-data ETL and REST API prototype to normalize multi-source parcel records, reconcile assessed and REO values, validate escrow/title checklist metadata, ingest historical ledger exports, and produce SHA-256/HMAC integrity audit events.

## License

MIT. See `LICENSE`.
