# JG Automotive – PPAP Technical Validation Assistant: build plan (one day)

## Context
JG Automotive's scope doc ("2-Day Minimal PoC Development Plan") asks for a web tool that takes one supplier
PPAP package (PDF/XLSX/XLS/DOCX), classifies each document, extracts technical data, runs three validation
modules (cross-document consistency, drawing vs. inspection, PFMEA vs. Control Plan) and produces evidence-backed
findings plus a downloadable PDF report. The repo is Techtic's empty POC starter (FastAPI + React/Vite +
Postgres + `app/llm.py` Anthropic wrapper + `eval/` harness). `poc/source/` is empty: **no real PPAP package
has been supplied**, so the build runs on synthetic PPAP packages with planted defects (the doc says to use
controlled test cases anyway, §7). Target: finish everything today, following poc-builder's 6 steps with
short checkpoints.

Guiding rules from the doc that shape every design choice:
- Numbers are never computed by the LLM (§3 Module 3). Tolerance math = Python `Decimal`.
- Every extracted value carries `source_document`, `source_page`, `confidence`. Missing values stay `null`, never invented (§4).
- Accuracy, traceability, explainability over features (closing section).
- No automated approval/rejection: overall status says "Engineering review required" / "No issues detected", never "Approved".

---

## Requirement traceability (every item in the doc → where it is built → how it is proven)

| # | Doc requirement | Built in | Proven by |
|---|---|---|---|
| M1.1 | Upload PDF, XLSX, XLS, DOCX; multiple files | `POST /api/reviews` (multipart) + Upload screen | test_api, Playwright |
| M1.2 | Extract text + tables | `app/extract.py` (pdfplumber + PyMuPDF, openpyxl, xlrd, python-docx) | unit tests per format |
| M1.3 | Classify into 7 types (Drawing, PFD, PFMEA, Control Plan, Dim. Inspection, MTR, Other) | `app/classify.py` LLM + keyword fallback | eval: classification accuracy |
| M1.4/5 | Structured JSON per doc, stored | `app/structure.py` → `Document.extracted` (JSON column) | eval: field accuracy |
| M2 | Part no., revision, material, special-char, PFD↔PFMEA, PFMEA↔CP mismatches | `app/rules/consistency.py` | eval: recall/precision per finding type |
| M2.2 | Normalize part no., revision, units, char IDs | `app/normalize.py` | unit tests |
| M2.4 | LLM semantic matching of steps/characteristics/failure modes | `app/matching.py` | eval: FMEA-CP gap recall on "renamed terminology" cases |
| M3 | Drawing vs inspection: match chars, normalize units, tolerance check, deviation, missing chars | `app/rules/dimensional.py` | unit tests (doc example 20.08 → +0.03) + eval |
| M3 note | No universal drawing parser; machine-readable drawing table | Drawing = PDF with characteristic table (and spec-override JSON input as fallback) | blockers.md note |
| M4 | PFMEA vs Control Plan: unmatched / weakly linked controls, severity-based priority | `app/rules/fmea_cp.py` | eval |
| §4 | 10-step flow, LLM explanation, risk classification | `app/pipeline.py`, `app/explain.py`, `config/rules.yaml` priorities | e2e test |
| §4 | Consistent JSON + source refs + confidence | `app/schemas.py` (pydantic) | schema tests |
| §4.10 | PDF report | `app/report.py` (ReportLab) | test downloads valid PDF; Playwright click |
| §6 S1 | Supplier name, part number, project reference, upload, Start review | `frontend` Upload screen | Playwright |
| §6 S2 | Docs processed, completeness, counts per module, overall status | Dashboard screen | Playwright |
| §6 S3 | Findings table (finding/category/priority), expandable: explanation, evidence, doc name, page, action; Download Report | Detail screen | Playwright |
| §7.1–8 | Acceptance criteria | `make eval` on held-out synthetic packages | `poc/eval_report.md` |
| §8 | Excluded items (Cp/Cpk, MSA, approval, CAD, ERP, users…) | Not built; listed under Defer in brief | brief |

Also: the user-entered Part Number on Screen 1 is checked against the documents (cheap, useful consistency finding).

---

## Architecture (backend `backend/app/`)

Pipeline (`pipeline.py`) runs the doc's 10 steps:
1. **Upload** – files saved to `data/uploads/<review_id>/` (git-ignored). `Review` row status `processing`.
2. **Extract** (`extract.py`) – each file → `pages: [{page, text, tables: [[cells]]}]`. Excel sheet = "page".
3. **Classify** (`classify.py`) – LLM (`llm.extract_json`) with first ~3k chars + filename → `{doc_type, confidence, reason}`. Keyword fallback from `config/classification.yaml` if LLM fails/low confidence.
4. **Structure** (`structure.py`) – per type:
   - Tables: deterministic header-synonym mapping (`config/header_map.yaml`, e.g. "Char No./Balloon/Item" → `characteristic_id`) — accurate, cheap, traceable.
   - Header fields (part no., revision, material, supplier): regex first, LLM fallback.
   - LLM fallback for a table whose headers are not recognised (returns rows with `confidence`).
   - Output pydantic models in `schemas.py`: `DrawingData`, `InspectionData`, `PfmeaData`, `ControlPlanData`, `ProcessFlowData`, `MaterialReportData`; every value wrapped with `source_page`, `confidence`.
5. **Normalize** (`normalize.py`) – part no. (upper, strip spaces/variants of dashes), revision (`"Rev. B"`, `"REV-B"` → `B`), units (in → mm, µm → mm), char IDs (`"C-1"`, `"1"`, `"Balloon 1"` → `C01`), material spec tokens.
6. **Map** (`matching.py`) – exact by step number / char ref → fuzzy (`difflib`, threshold in config) → LLM semantic match for leftovers (returns pair + rationale + confidence; below threshold = unmatched).
7. **Rules** (`rules/`) – deterministic checks, each returns `Finding`s:
   - `completeness.py`: required doc types present (drives "document completeness status").
   - `consistency.py`: part no., revision, material (Drawing vs MTR vs others), special-char flag drawing↔PFMEA↔CP, PFD steps missing from PFMEA, user-entered part no. vs docs.
   - `dimensional.py`: `Decimal` tolerance check, deviation above/below limit, missing characteristics, unit mismatch handled via normalization, non-numeric/blank measurements flagged (not guessed).
   - `fmea_cp.py`: failure mode with no CP control; matched but weak (no measurement technique / frequency / reaction plan); CP characteristic with no PFMEA row.
8. **Explain** (`explain.py`) – LLM writes the explanation + recommended action from the rule's facts (numbers injected verbatim, LLM told not to change them); template fallback when no API key.
9. **Risk classification** – priority from `config/rules.yaml` (e.g. rev/part/material mismatch High; OOT High; missing char Medium, High if special char; FMEA gap by severity ≥8 High, 5–7 Medium, else Low).
10. **Report** (`report.py`) – ReportLab PDF: header (supplier, part, project, date), SYNTHETIC banner when applicable, doc inventory + classification, summary counts, findings table, per-finding evidence (doc + page + values), disclaimer "AI-assisted review; not a PPAP approval".

DB (`models.py`, JSON columns work on Postgres + SQLite): `Review` (id, supplier, part_number, project_ref, status, summary JSON, created_at), `Document` (review_id, filename, file_type, doc_type, class_confidence, extracted JSON, error), `Finding` (review_id, category, title, priority, explanation, action, evidence JSON, rule_id, source).

API (`main.py` + `api_reviews.py`):
- `POST /api/reviews` – form fields + files → creates review, runs pipeline in FastAPI `BackgroundTasks`, returns id.
- `GET /api/reviews/{id}` – status + per-document progress + summary counts (dashboard; polled for processing status).
- `GET /api/reviews/{id}/findings` – findings with evidence.
- `GET /api/reviews/{id}/report.pdf` – generated PDF.

Config: `backend/app/config.py` (paths, thresholds), `config/classification.yaml`, `config/header_map.yaml`, `config/rules.yaml`, `config/prompts.yaml`. New deps in `backend/requirements.txt`: `pdfplumber`, `pymupdf`, `openpyxl`, `xlrd`, `python-docx`, `reportlab`, `pyyaml`. Reuse existing `app/llm.py` (`complete`, `extract_json`) — add a `max_tokens` arg pass-through to `extract_json` only.

## Frontend (`frontend/src/`)
Three screens, state-based routing in `App.tsx` (no router dependency); all calls in `api.ts`.
- `UploadScreen.tsx` – supplier, part no., project ref, multi-file input (accept .pdf,.xlsx,.xls,.docx), file list, "Start PPAP Review".
- `DashboardScreen.tsx` – processing status per document (polling), doc type + confidence, completeness checklist, counts: inconsistencies / dimensional NCs / FMEA-CP gaps, overall review status, SYNTHETIC badge.
- `ReviewScreen.tsx` – findings table (Finding, Category, Priority badge), filter by category/priority, row expands to explanation, evidence (doc name, page, values), recommended action; "Download Report" button.

## Synthetic data + harness (`scripts/generate_data.py`, `eval/run_eval.py`)
- Generator builds a **reference part master** (independent truth: part no., rev, material, ~12 characteristics with nominal/tolerances, process steps, failure modes) with fixed seed, then renders a full PPAP package per case:
  Drawing PDF (title block + characteristic table, ReportLab), PFD PDF, PFMEA XLSX, Control Plan XLSX, Dimensional Inspection XLSX (one case as .xls, one as PDF), MTR PDF, one DOCX supporting doc (PSW-like cover / "Other").
- Realistic noise: varied header wording ("Balloon No." vs "Char #"), "Rev. B" vs "B", inch units in one report, synonyms in CP vs PFMEA ("Bore diameter" vs "Hole Ø"), blank cells.
- Planted defects (ground truth in `data/ground_truth.json`): part-no mismatch, revision mismatch (doc example ABC-100 B vs A), material mismatch, OOT measurement (doc example 20.08 vs 19.95–20.05), characteristic missing from inspection, special-char flag inconsistent, PFMEA failure mode without CP control (doc example, S=8), PFD step missing in PFMEA, weak CP control. Plus **clean packages** to measure false positives.
- ~14 packages: 8 dev / 6 test (test held out, never tuned on). Ask `data-reviewer` subagent to check samples.
- `run_eval.py` runs the real pipeline on `data/test/` packages and reports (all labelled SYNTHETIC): classification accuracy, header-field + characteristic extraction accuracy, precision/recall per finding type, % findings with doc+page evidence, report generated OK, seconds and LLM calls per package. Reuse `eval/metrics.py` (`precision_recall_f1`, `field_accuracy`, `per_type_breakdown`). `--no-llm` flag to run rules-only.

Targets (go into `poc/poc_brief.md`): classification ≥95%; deterministic finding types (part/rev/material/OOT/missing char) recall 100%, precision ≥95%; FMEA-CP gap recall ≥85%, precision ≥80%; evidence coverage 100%; report generated 100%; < 90 s per package.

---

## Schedule for today (single developer = Claude, with user at checkpoints)

| Time | Step | Output |
|---|---|---|
| 0:00–0:20 | Step 1 brief + scope cut, blockers | `poc/poc_brief.md`, `poc/blockers.md` → **Checkpoint 1** (quick OK) |
| 0:20–1:30 | Step 2 generator + data spec, data-reviewer | `scripts/generate_data.py`, `poc/data_spec.md`, `data/` → **Checkpoint 2** (glance at one package) |
| 1:30–2:00 | Step 3 approach table; Step 4 eval harness (runs, scores 0) | `eval/run_eval.py` |
| 2:00–3:30 | Extract + classify + structure + normalize, models + upload API; tests | Module 1 measured |
| 3:30–4:30 | Dimensional rules + consistency rules + completeness; tests | Modules 2, 3 measured |
| 4:30–5:30 | Matching + FMEA-CP rules + explain + priority config | Module 4 measured |
| 5:30–6:15 | Report PDF + findings/report endpoints | Report |
| 6:15–7:30 | Frontend 3 screens; Playwright check | UI |
| 7:30–8:30 | Tune on dev only, final `make test`/`make lint`/`make eval`, eval-reviewer, `poc/eval_report.md`, `poc/demo_script.md`, README → **Checkpoint 3** | Demo-ready |

`make test` + `make eval` after each block; regressions fixed before moving on.

## Scope cut
- **Build now:** everything in the traceability table.
- **Stub:** none required; if time runs short, LLM explanation falls back to templates (still accurate).
- **Defer (doc §8 + ours):** Cp/Cpk/SPC, MSA, OCR of scanned drawings, CAD interpretation, full PPAP Level 1–5, approval/rejection, ERP/QMS, users/portal, history analytics, production deploy/security, CAPA workflows, Alembic.

## Blockers / open questions (`poc/blockers.md`)
- Real supplier PPAP package not provided → results are SYNTHETIC; drop it in `poc/source/` / `data/real/` (git-ignored) when available and re-run. If the real drawing is a scan, use a manually verified spec table (allowed by doc §3 M3).
- Priority / risk criteria (e.g. severity thresholds) need JG quality engineer confirmation ("subject to agreed risk criteria").
- `ANTHROPIC_API_KEY` must be in `.env`; Postgres DB via `make db-create`.
- No real client data until security hardening is done (deferred).

## Verification
1. `make setup && make db-create && make test && make lint` – all green; unit tests include doc examples (rev B vs A → High; 20.08 vs 19.95–20.05 → +0.03 High; S=8 failure mode with no CP control → gap).
2. `make data && make eval` – scores table vs targets, `eval/results.json`, labelled SYNTHETIC.
3. `make dev`, then Playwright: upload a test package on Screen 1 → Screen 2 shows all docs classified + counts → Screen 3 expand findings, check doc name + page → Download Report opens a valid PDF.
4. Walk through §7 acceptance criteria 1–8 one by one and tick them in `poc/eval_report.md`.
