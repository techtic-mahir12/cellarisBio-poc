VENV := backend/.venv
PY := $(VENV)/bin/python
RUFF := $(VENV)/bin/ruff

.PHONY: setup dev test lint data eval

setup:
	python3 -m venv $(VENV)
	$(PY) -m pip install -q --upgrade pip
	$(PY) -m pip install -q -r backend/requirements.txt
	cd frontend && npm install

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

eval:
	$(PY) eval/run_eval.py
