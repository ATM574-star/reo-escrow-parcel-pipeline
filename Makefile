.PHONY: setup test cov reset-db

setup:
	python -m pip install -r requirements.txt pytest pytest-cov

test:
	python -m pytest -v

cov:
	python -m pytest -v --cov=src --cov-report=term-missing

reset-db:
	rm -f reo_pipeline.sqlite3
	python -c "from src.db_schema import initialize_database; initialize_database('reo_pipeline.sqlite3'); print('Initialized clean SQLite database.')"
