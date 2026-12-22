install:
	uv pip install -e ".[dev]"

db-up:
	docker compose up -d

db-down:
	docker compose down

migrate:
	python src/db/migrate.py

load-data:
	python scripts/fetch_synthea_data.py
	python scripts/ingest_policies.py
	python scripts/build_eval_set.py

setup: install db-up migrate load-data

test:
	pytest tests/ -v
