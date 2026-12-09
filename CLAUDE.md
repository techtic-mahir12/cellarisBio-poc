# POC Starter: team rules for Claude

This repo is Techtic's starter template for client proof-of-concept (POC) builds.
For any new POC, use the `poc-builder` skill and follow its six steps and three checkpoints.

## Stack
- Backend: Python 3.10+, FastAPI, SQLAlchemy 2, PostgreSQL (SQLite fallback for tests) -> `backend/`
- Frontend: React + TypeScript + Vite -> `frontend/`
- AI: OpenAI API via the `openai` Python SDK (provider changed from Anthropic by the user). Model name comes from config, never hard-coded.
- Database: PostgreSQL already installed locally (no Docker). Connection from `DATABASE_URL` in `.env` locally and env vars on servers.
- Database default is PostgreSQL. Alternatives only via `docs/recipes/` and a recorded reason in `poc/poc_brief.md`.

## Commands
- `make env`    create `.env` from `.env.example` if missing
- `make setup`  `env`, then install backend and frontend dependencies
- `make db-create` create this POC's Postgres database (local only)
- `make db-check`  test the database connection
- `make db-reset`  drop and recreate tables from models (local only)
- `make dev`    run backend (port 8000) and frontend (port 5173)
- `make test`   backend tests (pytest)
- `make lint`   ruff for Python
- `make data`   run `scripts/generate_data.py`
- `make eval`   run `eval/run_eval.py` and print the scores

## Folder rules
- `poc/`        brief, data spec, blockers, eval report, demo script (markdown)
- `data/dev/`   tuning data; `data/test/` held-out data. Never tune prompts or thresholds on `data/test/`.
- `eval/`       test harness and `results.json`
- `scripts/`    data generator and utilities
- `poc/source/` client scope documents (git-ignored); `data/real/` real client samples (git-ignored)

## Working rules
1. Test harness before the app. A feature is done only when it is measured by `make eval`.
2. Run `make test` and `make eval` after each feature. Fix regressions before moving on.
3. Label any score from synthetic data as SYNTHETIC in reports and the UI.
4. Thresholds, rules and prompts live in config files (`backend/app/config.py` or `config/*.yaml`), not in code.
5. Default to LLM + rules + statistics. Propose model training only if the brief requires it, and explain why.
6. Secrets go in `.env` only. Never commit `.env`, API keys or client data.
7. Never use real client data for training. Real samples stay out of git unless the user says otherwise.
8. If requirements are unclear, ask. Do not invent features or integrations not in `poc/poc_brief.md`.
9. Anything you cannot do (licensed data, real samples, domain validation, security sign-off) goes in `poc/blockers.md`.
10. Keep it a POC: thinnest working path first, no premature abstraction, no extra services.
11. Never hard-code connection strings or credentials; read them from settings.
12. POC database: tables come from models on startup; run `make db-reset` locally after model changes. Do not add Alembic unless the brief says the POC will become a pilot.
13. Never run `db-create` or `db-reset` against a non-local database.

## Code style
- Python: ruff (line length 110), type hints on public functions, small modules.
- TypeScript: functional components, keep API calls in `frontend/src/api.ts`.
- Write a short test for each new backend endpoint or rule.

## Tooling
- Create and edit files with the Edit/Write tools, not Bash heredocs or sed, so the lint hook runs on every change.
- Use Playwright (MCP) to check UI changes in the browser before calling a UI task done.
