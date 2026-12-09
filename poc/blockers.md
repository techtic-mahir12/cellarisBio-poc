# Blockers

Things that cannot be done without the client or a third party (licensed data, real samples,
domain-rule validation, legal/security sign-off).

| # | Blocker | Why it matters | Owner | Status |
|---|---------|----------------|-------|--------|
| a | No real supplier PPAP package yet | All scores are SYNTHETIC and say nothing about real-world accuracy. Real layouts, scans and wording will lower extraction accuracy until tuned. | JG | Open |
| b | **DECISION NEEDED FROM JG:** may a real supplier's PPAP be sent to the OpenAI API for the demo? | Classification, fallback extraction, semantic matching and explanations send document text to an external LLM. Supplier documents may be under NDA. | JG (legal/IT) | Open. Until confirmed, synthetic data only. |
| c | Drawings are read from a machine-readable characteristic table (or a manually verified spec JSON), not real CAD or ballooned drawings | Real drawings are scans/CAD; a universal drawing parser is out of scope (scope doc, Module 3). Must be stated in the demo. | Techtic / JG | Accepted limitation |
| d | Risk thresholds (e.g. severity >= 8 = High) need JG quality-engineer confirmation | Finding priority depends on them. Kept in `config/rules.yaml`. | JG quality engineer | Open |
| e | "Required documents" list for the completeness check needs JG confirmation | Completeness status depends on it. Kept in `config/rules.yaml`. | JG quality engineer | Open |
| f | Special-characteristic symbols/markers used by real suppliers | Synthetic data uses diamond, SC, CC and text flags; real packages may differ. List is in `config/special_characteristics.yaml`. | JG | Open |
| g | `OPENAI_API_KEY` and local Postgres credentials in `.env` | LLM steps need the key; without it only rules-only (`--no-llm`) runs. | Techtic | Open |
| h | No OCR service | Scanned PDFs are reported as "no text extracted - manual review". | Techtic | Deferred |
| i | Security sign-off | No real client data until hardening is done. | Techtic / JG | Deferred |

## Added in Part 2
- **LLM fallbacks unmeasured:** no `OPENAI_API_KEY`. Column-mapping, semantic matching and explanation paths are only unit-tested with mocks. Held-out extraction on unseen wording is poor without them (`poc/eval_report.md`).
- **Real-data decision (JG):** may a real supplier PPAP be sent to the OpenAI API? Until answered, all results are SYNTHETIC.
- **Risk thresholds, required documents, special-characteristic markers:** still pending JG confirmation (`config/rules.yaml`, `config/special_characteristics.yaml`).
- ~~**Acceptance criteria wording:**~~ resolved: `poc/eval_report.md` now uses the section 7 wording from JG's PDF.

## Requirements review against JG's plan (2026-12-09)
- **Manual drawing spec now uploadable:** `.json` added to the allowed upload types (doc section 3 Module 3 allows a
  manually verified specification instead of a drawing). Scanned and CAD drawings still need one; no OCR (h).
- **Temporary storage (doc section 5):** uploaded files are deleted once a review finishes
  (`delete_uploads_after_review` in `backend/app/config.py`). Results stay in the database. The database itself
  is the remote Postgres server reached through an SSH tunnel; the app fails if the tunnel is down.
- **No fresh held-out set:** `data/test` was tuned on during the OpenAI fixes. Any accuracy claim on new layouts
  needs a new unseen set or the real package (a).
- **Structured JSON shape:** drawing and inspection data are stored separately and linked in the checks, not as one
  combined list as in the doc's example. Every value still has source document, page and confidence.
