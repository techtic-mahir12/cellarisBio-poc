VENV := backend/.venv
PY := $(VENV)/bin/python
RUFF := $(VENV)/bin/ruff

.PHONY: env setup dev test lint data eval db-create db-check db-reset

env:
	@if [ -f .env ]; then echo ".env already exists."; \
	else cp .env.example .env; echo "Created .env. Edit .env with your Postgres user/password and a database name for this POC."; fi

setup: env
	python3 -m venv $(VENV)
	$(PY) -m pip install -q --upgrade pip
	$(PY) -m pip install -q -r backend/requirements.txt
	cd frontend && npm install

# Postgres must already be running; make does not start any database.
dev:
	@trap 'kill 0' INT TERM EXIT; \
	(cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000) & \
	(cd frontend && npm run dev) & \
	wait

test:
	cd backend && .venv/bin/python -m pytest -q tests ../eval

lint:
	$(RUFF) check --config backend/pyproject.toml backend scripts eval

data:
	$(PY) scripts/generate_data.py

# Convert the supplied CellarisBio_POC_synthetic_data folder into the format the app loads (data/ext/{dev,test}).
EXTERNAL_DATA ?= ../CellarisBio_POC_synthetic_data/data
data-ext:
	$(PY) scripts/import_external_data.py --src $(EXTERNAL_DATA) --out data/ext

eval:
	$(PY) eval/run_eval.py

db-create:
	$(PY) scripts/db_create.py

db-check:
	$(PY) scripts/db_check.py

db-reset:
	$(PY) scripts/db_reset.py
