# Build plan and loop (CellarisBio signal-driven CRM POC)

Source: `poc/source/scope.pdf` (git-ignored). Rules: `CLAUDE.md` and the `poc-builder` skill.
No Docker. Postgres 16 is the database (see `poc_brief.md`, "Database choice"); SQLite is used by the unit tests.

## The loop (every change)

1. Build it.
2. `make test` and `make eval` (and `python eval/run_eval.py --db postgres` for the Postgres run).
3. Update the rows of `poc/coverage.md` it covers. A row is DONE only when a test or an eval metric proves it;
   otherwise it goes to `poc/blockers.md`.
4. Fix, repeat, until every row is DONE or BLOCKED with a reason.

## Phases

| # | Phase | Output | State |
|---|-------|--------|-------|
| 0 | Setup | spec copied, venv, deps, plan, coverage matrix | done |
| 1 | Brief (Step 1) | `poc_brief.md`, `blockers.md` | done |
| 2 | Data (Step 2) | seeded generator, dev + test, truth files, `data_spec.md`, data review | done |
| 3 | Eval harness (Step 4) | `eval/run_eval.py` scoring S1-S12, invariant checker, dashboard reference | done |
| 4 | Build M1..M8 (Step 5) | models, adapters, engine, guards, workflows, drafting, chatbot, API, MCP, UI | done |
| 5 | Report (Step 6) | review pass, UI check, `eval_report.md`, `demo_script.md`, README | done |
| 6 | Second verification and fixes | enrichment stand-in, guard attribution + isolation, D4/D5 labels, S12 scope, Postgres eval, docs | done (see `eval_report.md`, "Second verification pass") |

## Honest-measurement decisions

- Thresholds are tuned on `data/dev` only. `make eval` reads `data/test` and `truth/` only in the harness.
- Every score is labelled SYNTHETIC. `eval/results.json` records `llm_mode` and `db_backend`.
- Scores in offline (rules) mode are reported separately from LLM-mode scores and never mixed.
- Evidence is kept: `poc/eval_results_<date>_<db>_<llm>.json` is a dated copy of the run behind the report
  (`eval/results.json` itself is git-ignored and is overwritten by each run).
