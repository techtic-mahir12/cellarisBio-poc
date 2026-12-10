# POC Starter

Techtic's template for client proof-of-concept builds: FastAPI backend, React + TypeScript frontend,
a synthetic-data generator and an evaluation harness. It contains no POC-specific features.

## Prerequisites
- Python 3.10+, Node 18+, and PostgreSQL already installed and running locally

## Quick start
```bash
make setup     # creates .env from .env.example and installs dependencies
# edit .env: your Postgres user/password + a database name for this POC (and OPENAI_API_KEY)
make db-create
make db-check
make dev       # backend :8000, frontend :5173
```
Details: [docs/local-database.md](docs/local-database.md). Deploying: [docs/deploy.md](docs/deploy.md).
Try the example data and scoring with `make data && make eval`.

CellarisBio POC notes:
- `make eval` scores `data/test` on a temp SQLite file. `python eval/run_eval.py --db postgres` runs the same
  evaluation inside a throwaway schema of the Postgres in `.env` and drops that schema afterwards.
  `LLM_MODE=offline` forces the rules mode (no API calls, S8 reads NOT RUN).
- The LLM is OpenAI `gpt-4o` through `backend/app/llm.py` (see `poc/poc_brief.md`, "LLM provider").
- Never run `make db-create` or `make db-reset` against the shared Postgres in `.env`.
- Results and status: `poc/eval_report.md`, `poc/coverage.md`, `poc/blockers.md`, `poc/demo_script.md`.

## Make targets
| Target | What it does |
|--------|--------------|
| `make env` | Copy `.env.example` to `.env` if missing |
| `make setup` | `env`, then create `backend/.venv` and install Python and npm dependencies |
| `make dev` | Run backend (8000) and frontend (5173). Does not start a database |
| `make test` | pytest for `backend/tests` and `eval/` (SQLite unless `TEST_DATABASE_URL` is set) |
| `make lint` | ruff on `backend`, `scripts`, `eval` |
| `make data` | Run `scripts/generate_data.py` |
| `make eval` | Run `eval/run_eval.py` on `data/test` and write `eval/results.json` |
| `make db-create` | Create this POC's Postgres database if missing (local only) |
| `make db-check` | Test the database connection |
| `make db-reset` | Drop and recreate all tables from models (local only, asks to confirm, `FORCE=1` skips) |

## Layout
```
backend/    FastAPI app (app/), tests
frontend/   Vite + React + TypeScript
poc/        brief, data spec, blockers, eval report, demo script
data/       dev/ (tuning), test/ (held out), ground_truth.json
eval/       metrics.py, run_eval.py, results.json
scripts/    generate_data.py, db_create.py, db_check.py, db_reset.py
config/     tunable thresholds, rules, prompts
docs/       local-database.md, deploy.md, recipes/
.claude/    skill, subagents, lint hook
```

## Starting a new POC
Copy this template, open `claude`, and run `/poc-builder` with the scope document.
