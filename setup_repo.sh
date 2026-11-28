#!/usr/bin/env bash
set -euo pipefail

python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp -n .env.example .env || true
python -c 'from src.db_schema import initialize_database; initialize_database()'
echo 'Setup complete. Activate with: source .venv/bin/activate'
echo 'Run tests with: pytest -q'
echo 'Start API with: flask --app src.api run'
