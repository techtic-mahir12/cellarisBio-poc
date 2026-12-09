# POC Brief: JG Automotive PPAP Technical Validation Assistant

_Source: "JG Automotive – 2-Day Minimal PoC Development Plan". Full build plan: `poc/build_plan.md`._
_All scores in this POC are **SYNTHETIC** until a real supplier package is available._

## Objective
Show that AI plus deterministic rules can take one supplier PPAP package, classify and extract each
document, and find technical gaps even when every mandatory document is present: cross-document
inconsistencies, drawing-vs-inspection non-conformances, and PFMEA-vs-Control Plan coverage gaps.
Output is an evidence-backed findings list and a downloadable PDF review report. The tool never
approves or rejects a supplier; the overall status is only "Engineering review required" or
"No issues detected".

## POC type
Document extraction / audit (playbook), with a rules engine for checks and an LLM for classification,
fallback extraction, semantic matching and explanations.

## Success criteria (SYNTHETIC, measured on held-out `data/test/`)
| Metric | Target | How measured |
|--------|--------|--------------|
| Document classification accuracy | >= 95% | `eval/run_eval.py` vs ground truth |
| Header-field extraction accuracy (part no., revision, material) | >= 95% | field-level exact match after normalization |
| Characteristic extraction accuracy (drawing + inspection, all samples) | >= 95% | per-characteristic match vs ground truth |
| Deterministic findings (part/rev/material mismatch, out-of-tolerance, missing characteristic): recall | 100% | per planted defect type |
| Deterministic findings: precision | >= 95% | clean packages + non-planted findings count as false positives |
| FMEA-Control Plan gap: recall / precision | >= 85% / >= 80% | per planted gap |
| Findings with document name + page evidence | 100% | evidence check |
| Report generated | 100% of packages | PDF opens and has findings |
| Processing time per package | < 90 s | wall clock |

## Scope (one day, one developer)
**Build now:**
- Upload (PDF, XLSX, XLS, DOCX), multi-file, text and table extraction, classification into 7 types.
- Structured JSON per document with source page and confidence; missing values stay null.
- Normalization of part numbers, revisions, units, characteristic IDs.
- Module 2 cross-document consistency, Module 3 drawing vs inspection (strongest demo), Module 4
  PFMEA vs Control Plan, completeness check.
- Findings with evidence, priority from config; PDF report; three-screen web UI.

**Stub / fake:**
- Drawings are a machine-readable characteristic table (or manually verified spec JSON), not real
  CAD or ballooned drawings. State this in the demo.

**Second wave (only if time remains):** spec-JSON upload UI, finding filters, DOCX table edge cases.

**Defer (scope doc section 8 plus ours):** Cp/Cpk and SPC, MSA, OCR and scanned-drawing parsing,
CAD interpretation, full PPAP Level 1-5, automated approval/rejection, ERP/QMS integration, users and
supplier portal, supplier history analytics, production deployment and security hardening,
corrective-action workflows, Alembic migrations.

## Assumptions
- No real supplier package has been supplied; synthetic packages with planted defects stand in.
- Drawing characteristics come from a table in a PDF (or a spec JSON), one row per characteristic.
- A PDF with no extractable text is flagged "no text extracted - manual review"; there is no OCR.
- Units handled: mm, in, um. Anything else is flagged, not guessed.
- Basic/reference dimensions and GD&T callouts are listed as "not checkable" with a reason; they are
  never silently compared.
- Required-document list and risk thresholds are config values pending JG confirmation.

## Open questions for the client
- May a real supplier PPAP be sent to the OpenAI API for the demo? (Decision needed, see blockers.)
- Which documents are required for the completeness check (PSW, MSA, capability, etc. are out of scope)?
- Risk criteria: is severity >= 8 High, 5-7 Medium, <= 4 Low acceptable?
- Which special-characteristic symbols/markers do JG suppliers actually use?
- Will real drawings be provided as tables, spec sheets, or scans?

## External dependencies and blockers
See `blockers.md`. Needs `OPENAI_API_KEY` in `.env` for LLM steps; rules-only mode (`--no-llm`)
works without it.

## Throughput
One package (about 7 documents) per review, sequential processing; target < 90 s per package. No
concurrency requirement.

## Database choice
PostgreSQL (default per template) via `DATABASE_URL`; SQLite fallback for tests and when `.env` is
unset. Results are stored as JSON columns (works on both). No Alembic: tables come from models at
startup. No real client data until security hardening is done.

## Approach
| Component | Method (LLM / rules / stats / ML) | Why | Fallback |
|-----------|-----------------------------------|-----|----------|
| Text/table extraction | pdfplumber + PyMuPDF, openpyxl, xlrd, python-docx | Deterministic, traceable page refs | PDF with no text -> "manual review" status |
| Classification | LLM on first ~3k chars + filename | Handles varied wording | Keyword scoring from `config/classification.yaml` |
| Table structuring | Header-synonym mapping (`config/header_map.yaml`) | Accurate, cheap, auditable | LLM fallback for unrecognised headers |
| Header fields (part no., rev, material) | Regex, then LLM | Mostly fixed labels | Left null with low confidence |
| Normalization | Python | Deterministic | Flag unknown units |
| Tolerance comparison | Python `Decimal` | Doc forbids LLM math | None |
| Cross-document checks | Python rules | Explainable | None |
| Step/characteristic/failure-mode mapping | Exact -> fuzzy -> LLM semantic match | Terminology differs between docs | Unmatched = reported as gap for human check |
| Finding explanation | LLM from rule facts (numbers injected verbatim) | Readable text | Template text |
| Risk classification | Config rules | Pending JG criteria | None |
| Report | ReportLab PDF | Requested output | None |
