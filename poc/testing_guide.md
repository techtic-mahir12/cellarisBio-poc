# Testing the POC in the browser

All data is SYNTHETIC. Nothing here sends real email: every platform is a mock that writes to `runtime/outbox/`.

## 1. One-time setup

| Step | Command / action |
|---|---|
| Backend deps | `cd poc-starter && python3 -m venv backend/.venv && backend/.venv/bin/pip install -r backend/requirements.txt` (or `make setup`) |
| Frontend deps | `cd frontend && npm install` |
| `.env` | `make env` creates it. Keys that matter: `DATABASE_URL`, `OPENAI_API_KEY`, `LLM_MODEL`, `VITE_API_URL`, `CORS_ORIGINS` |
| Database | See 1.1 |
| LLM | See 1.2 |
| Data | `data/dev` and `data/test` already exist. Rebuild with `make data` (fixed seeds, same result every time) |

### 1.1 Database: pick one
- **Easiest, safest: SQLite.** Set `DATABASE_URL=sqlite:////tmp/poc_ui.db` (or leave it empty for `poc.db`).
- **Local Postgres** (port 5432): `make db-create`, then `make db-check`.
- **Check your current `.env` before running.** It points at port **5433**, which your comment says is the SSH tunnel to a
  remote server (`ssh -L 5433:127.0.0.1:5432 ...`). Running the app there creates the POC tables in database
  `poc_starter` on that remote server. Use SQLite or local 5432 for testing unless that is what you want.
  Never run `make db-create` or `make db-reset` against a remote database.

### 1.2 LLM: online or offline
- **Online (real model):** `OPENAI_API_KEY` set in `.env`, `LLM_MODEL=gpt-4o`. Stage inference, drafts, chatbot answers and card reading use the model. A full cycle takes about 2.5 minutes and costs about $0.80.
- **Offline (rules only):** `LLM_MODE=offline` (env var or `.env`). Free, about 15 seconds. Card photos cannot be read in this mode.
- If you see HTTP 429 "no credits remaining", add credits or use offline mode.

## 2. Start the app

```bash
# terminal 1: API
cd poc-starter/backend
DATASET_DIR=data/dev .venv/bin/uvicorn app.main:app --port 8000
# terminal 2: web app
cd poc-starter/frontend && npm run dev      # http://localhost:5173
```
`make dev` starts both. If port 8000 or 5173 is taken, use other ports and set `VITE_API_URL=http://localhost:<api port>` for the frontend and put the frontend origin in `CORS_ORIGINS`.
Health check: open `http://localhost:8000/api/health` (should return `{"status":"ok"}`).

## 3. Load the test data
The app starts empty and runs on **your supplied dataset** (`CellarisBio_POC_synthetic_data`, converted to the app's
format in `data/ext/test`; the folder is chosen by `DATASET_DIR`, default `data/ext/test`). It no longer loads the
generated demo people. In the web app press **Workflows -> Run cycle**, then run W1-W5 if you want their actions.

To (re)build the converted data from your folder:
```bash
make data-ext        # or: python scripts/import_external_data.py --src <folder>/data --out data/ext
```
To use the dev split instead, start the API with `DATASET_DIR=data/ext/dev`.
Run the cycle once per database. To start over: stop the API and delete the SQLite file (or `make db-reset` on local
Postgres). Schema changes no longer need a reset: on startup the API adds any missing columns to existing tables, and
its log says which database it is using (host, port, name; no password). Check that line before loading data.

**Download for a client or user:** the top bar has a **SYNTHETIC DATA** badge and a **Test data download** button. It
downloads the dataset the app runs on as a zip (fixtures, threads, card images, knowledge base, voice samples; no
ground truth). Same file: `GET /api/testdata/download`.

Known limits of the converted data:
- About 3.5k events load, not the 5k+ in the source README. The adapters only take the event types they understand;
  Instantly bounces and unsubscribes become suppressions (the reason shows opt-out), SES subscription events are dropped.
- W2 uses campaign `ses_1` (August newsletter). To run the other newsletter, run W2 with `{"campaign":"ses_2"}`.
- The 20 card images need online mode (OpenAI key) to be read.
- `make eval` scores the built-in generated sets (`data/dev`, `data/test`, kept only for `make eval` and the tests).
  Spot check on your folder: offline rules matched the stage in its truth for 117 of 120 threads and flagged 10 of 12
  ambiguous threads; tier matched for about 96% of contacts. Other truth files in your folder use other formats and are not scored.
- The supplied threads contain no prices, so deal values are placeholders by product (`est_value_by_deal_type` in
  `config/tiers.yaml`), used by the forecast until real values exist.
- A contact on both Apollo and Instantly goes out via the first platform in `platform_preference` (`config/tiers.yaml`,
  default Apollo). Your folder's routing truth gives Instantly to some people who have no Instantly record, so about
  13% of Tier 1 senders differ from it; this is a client decision, listed in `poc/poc_brief.md`.

## 4. What you should see after the cycle (`data/ext/test`)
| Screen | Expected |
|---|---|
| Dashboard | 294 unique contacts; webinar 35 attended / 60 registered; chatbot leads 18 (9 escalations); pipeline by stage Leads 12, Qualify 16, Sign CDA 14, Proposal 16, Negotiate 13, Win 13, Lose 11, Silent 14, Old clients 11; sender health: Amanda **degraded** (domain `trycellaris.example`, bounce 6.5%), others healthy |
| Pipeline | 120 deals; amber outline = stage call held for review (open the deal to approve or reject it) |
| Contact detail | Opens from a name in the queue, a deal, or the dashboard's prospecting table |
| Approval queue | ~224 proposed actions after the cycle (more after W1-W5), plus a "Blocked by guard" tab |
| Audit log | newest 200 by default; choose 500 / 1000 / 5000 or search |

## 5. Test each feature (matches the 9-step demo)

| # | What to do in the browser | Pass when |
|---|---|---|
| 1 | Audit log: search `stage` | Stage changes appear with confidence; open a deal to see quoted evidence |
| 2 | Open a contact from the queue, a deal or the dashboard's prospecting table, and pick one with several sources | One record, several sources, merge reasons listed |
| 3 | Contact page: **Stop all outreach** button | Active enrolments stop; Audit log shows the block (search `G1`) |
| 4 | Workflows: Run W3 (webinar) | Attendee and no-show enrolments, Q&A asker gets an Elmar task and a draft |
| 5 | Workflows: upload `images/card_01.png` and `card_02.png` from the data folder (needs online mode) | Extracted fields with confidence; matched contacts get a draft (Tier 3) or an enrolment |
| 6 | Approval queue: find a Tier 3 draft, accept it | It lands in the Outlook drafts folder (mock), never as a send. Try the **Blocked by guard** tab to see refused sends |
| 7 | Demo website -> chat bubble: ask "What is OTI used for?" then "How much does a project cost?" | A cited answer, then a polite hand-off; an escalation task appears in the queue |
| 8 | Approval queue: Accept / Reject / edit a draft; Tier 2 toggle | Status changes; Dashboard and Audit log update |
| 9 | Dashboard | Raw vs bot-adjusted opens/clicks per campaign; sender health (Alexa shows unhealthy: that is the planted G5 case) |

Safety checks: on a contact page press **Enrol in automated sequence**: a Tier 3 contact is refused by G2, a suppressed contact by G1, a contact already in a sequence by G3, a paused contact by G4. G5 blocks a send from an unhealthy sending domain only; a sender with one bad domain stays usable on its healthy ones (shown as degraded). Every refusal is in the Audit log.

Stage calls the model is unsure about show on the board with an amber edge and "in review"; the deal page shows the evidence.

The **Tier 2 review** checkbox on the approval queue is stored and applies from the next cycle: on, Tier 2 enrolments wait in the queue; off, they go out (the safety rules still check them).

## 6. Control from Claude (MCP)
```bash
claude mcp add cellarisbio -- /abs/path/poc-starter/backend/.venv/bin/python -m mcp_server
```
Run it from `backend/` (or add `--env PYTHONPATH=/abs/path/poc-starter/backend`). It uses the same `.env` and database as the web app, so load the data first. Prompts to try: "What changed in the pipeline since Monday?", "What is waiting for my approval?", "Stop all outreach to <email>", "Are all our sending domains healthy?", "Approve Elmar's drafts". Every call is logged in the Audit log with actor `claude`.

## 7. Scores
`make eval` runs the cycle and W1-W5 on `data/test` and writes `eval/results.json`. Use `LLM_MODE=offline make eval` for the free rule-based run. Reports: `poc/eval_report.md`.

## 8. Troubleshooting
| Symptom | Fix |
|---|---|
| "Cannot reach the API" in the UI | API not running, or `VITE_API_URL` wrong, or the frontend origin missing from `CORS_ORIGINS` |
| Empty screens | You have not run the cycle for this database |
| Cycle is slow or fails with 429 | Online mode needs credits; try `LLM_MODE=offline` |
| Card upload says "needs a vision LLM" | Offline mode; set `OPENAI_API_KEY` and unset `LLM_MODE` |
| Port already in use | Pick another port (section 2) |
