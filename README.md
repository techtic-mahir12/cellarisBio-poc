# POC Starter

Techtic's template for client proof-of-concept builds: FastAPI backend, React + TypeScript frontend,
a synthetic-data generator and an evaluation harness. It contains no POC-specific features.

## Prerequisites
- Python 3.10+ (3.12 recommended), Node 18+, Docker (optional, for PostgreSQL)

## Quick start
```bash
cp .env.example .env      # add your ANTHROPIC_API_KEY
make setup
make data && make eval    # generate example data and score it
make dev                  # backend :8000, frontend :5173
```
Optional PostgreSQL: `docker compose up -d`, then set `DATABASE_URL` in `.env`
(`postgresql+psycopg://poc:poc@localhost:5432/poc`). The default is SQLite.

## Make targets
| Target | What it does |
|--------|--------------|
| `make setup` | Create `backend/.venv`, install Python and npm dependencies |
| `make dev` | Run backend (8000) and frontend (5173) |
| `make test` | pytest for `backend/tests` and `eval/` |
| `make lint` | ruff on `backend`, `scripts`, `eval` |
| `make data` | Run `scripts/generate_data.py` |
| `make eval` | Run `eval/run_eval.py` on `data/test` and write `eval/results.json` |

## Layout
```
backend/    FastAPI app (app/), tests, Dockerfile
frontend/   Vite + React + TypeScript
poc/        brief, data spec, blockers, eval report, demo script
data/       dev/ (tuning), test/ (held out), ground_truth.json
eval/       metrics.py, run_eval.py, results.json
scripts/    generate_data.py
config/     tunable thresholds, rules, prompts
.claude/    skill, subagents, lint hook
```

## Starting a new POC
Copy this template, open `claude`, and run `/poc-builder` with the scope document.
