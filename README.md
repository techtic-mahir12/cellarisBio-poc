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

## JG Automotive PPAP assistant (this repo's POC, Parts 1 and 2 built)
Plan: [poc/build_plan.md](poc/build_plan.md). Brief and scope: [poc/poc_brief.md](poc/poc_brief.md). Blockers:
[poc/blockers.md](poc/blockers.md). Synthetic data: [poc/data_spec.md](poc/data_spec.md). Results and honest limits:
[poc/eval_report.md](poc/eval_report.md). Demo: [poc/demo_script.md](poc/demo_script.md). **All scores are SYNTHETIC.**

Pipeline: upload -> extract -> classify -> structure -> normalise -> validate (completeness, consistency,
drawing vs inspection with Decimal maths, PFMEA vs Control Plan) -> explain -> PDF report. UI: Upload, Dashboard,
Detailed Review with Download Report. API: `POST /api/reviews`, `GET /api/reviews/{id}`,
`GET /api/reviews/{id}/findings`, `GET /api/reviews/{id}/report.pdf`. The tool never approves or rejects.
Rules and thresholds: `config/rules.yaml`. Held-out result: rules-only extraction does not generalise to unseen
table wording yet (see the eval report).
```bash
make data                                   # 14 dev + 6 held-out test synthetic packages
make test-zip                               # data/test_data.zip for the "Download test data" link (Upload screen)
make test                                   # unit tests (no real LLM calls)
make dev                                    # app on :5173 (backend :8000)
make eval                                   # rules-only score on data/test (held out)
python eval/run_eval.py --split dev         # tuning data
```
Without `OPENAI_API_KEY` the pipeline runs rules-only (keyword classification, no LLM fallbacks); with a key
it uses the LLM for classification and for unrecognised headers. The local database defaults to SQLite until
`DATABASE_URL` is set in `.env`.

Uploads: PDF, XLSX, XLS, DOCX and `.json`. A `.json` file is a manually verified drawing specification, for
drawings that are scans or CAD (no OCR). It is treated as the Engineering Drawing:
```json
{"part_number": "ABC-100", "revision": "B", "material": "EN AW-6061-T6",
 "characteristics": [{"characteristic_id": "C01", "name": "Outer diameter", "nominal": "20.00",
                      "upper_tol": "0.05", "lower_tol": "-0.05", "unit": "mm", "special": "CC"}]}
```
Limits can be given as `lower_limit` / `upper_limit` instead of tolerances. Uploaded files are deleted once a
review finishes (`delete_uploads_after_review` in `backend/app/config.py`); findings and the report stay in the
database.

## Starting a new POC
Copy this template, open `claude`, and run `/poc-builder` with the scope document.
