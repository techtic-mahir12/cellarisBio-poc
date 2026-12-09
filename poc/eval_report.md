# Evaluation report (all numbers SYNTHETIC, rules-only, 0 LLM calls)

Run: `make eval` on `data/test/` (6 packages, 42 documents), no `OPENAI_API_KEY`, so every LLM fallback
(classification, column mapping, header fields, semantic matching, explanations) is **unmeasured**. Raw output:
`eval/results_test_final.json`. Tuning data: `data/dev/` (14 packages). Unit tests: 126 pass. Lint clean.

## Result: the held-out set does NOT meet the targets

| Metric | Target | Held-out test | Dev (tuned, not evidence) |
|---|---|---|---|
| Classification accuracy | 0.95 | **1.00** | 1.00 |
| Scanned-PDF detection | 1.00 | **1.00** | 1.00 |
| Header fields (part no. / rev / material) | 0.95 | 0.94 (1.00 / 1.00 / **0.45**) | 1.00 |
| Drawing characteristic extraction | 0.95 | **0.00** | 1.00 |
| Inspection characteristic extraction | 0.95 | **0.49** | 1.00 |
| PFMEA / Control Plan / PFD row recall | none | 0.47 / 0.51 / 0.50 | 1.00 |
| Deterministic findings recall | 1.00 | part no., revision: 1/1 each; material 0/1, out-of-tolerance 0/1, missing characteristic 0/1 | all found |
| PFD-PFMEA gap | none | 1/1 | 1/1 |
| FMEA-CP gap recall / precision | 0.85 / 0.80 | recall 0/2, precision 0/12 | 3/3, 1.00 |
| Weak control, special-flag inconsistency | none | 0/1, 0/1 | found |
| Unexpected findings | precision 0.95 | 24 (16 on clean packages), plus 9 "comparison not possible" | 0 |
| Findings with document + page evidence | 1.00 | 0.76 (the 9 comparison-not-possible findings have no page) | 1.00 |
| Report generated | 1.00 | 1.00 | 1.00 |
| Seconds per package | 90 | 0.9 | 0.7 |

Planted defects found on the held-out set: 3 of 9 defect instances by type-and-item.

## Why the held-out set fails
Round-2 test packages use column wording the config has never seen (e.g. "Dim. Ref", "Pos.", "Dimension and
Tolerance", "Target", "Lower Spec", "Mode of Failure", "Feature to Control"). Only 25 of 56 distinct test
headers appear verbatim in `config/header_map.yaml`. The drawing table is not recognised at all, so drawing
accuracy is 0 and downstream rules cannot run. The designed remedy is the LLM column-mapping fallback, which
has not been run (no API key). Until it is measured, rules-only extraction should be treated as working only on
layouts it was tuned on.

Guards turn most of this into "comparison not possible: manual review" rather than false findings, but 16
false findings still appeared on clean test packages. Those guard findings are counted separately (9), not
hidden: they are a failure to compare, not a pass.

## Disclosure (from the independent eval review)
- Round-1 test packages were read after the first run and became dev packages dev-09..14. Their first-run
  scores are in `eval/results_test_v1_first_run.json` (header 0.75, drawing 0.85, Control Plan rows 0.00).
- Round 2 is **not strictly clean**: styles P/Q were written about 40 seconds after I added generic AIAG terms
  to `config/header_map.yaml` (e.g. "rev level", "drawing number"), so a few P/Q headers may match because of
  that ordering. The score is therefore, if anything, optimistic. Nothing was changed after the round-2 run.
- All styles share one part master (same 12 characteristics, same names). Layout and wording are held out,
  characteristic names and the matching synonyms are not.
- The package-level precision/recall in `results.json` counts any non-scan finding as "defective" and is weak
  evidence; ignore it. Defect matching keys on type plus item (document, characteristic, failure mode or step) but
  does not compare reported values with the planted values.
- Evidence coverage measures that a document and page are cited, not that the citation is correct.
- Synthetic data only: clean templates, easy defects (+0.03 beyond a limit), clean scans (see `data_spec.md`).

## Acceptance criteria 1-8
The numbered section 7 text of JG's PDF was not available to me when writing this, so I map the eight
checks as recorded in `poc/poc_brief.md`. Please confirm against the PDF.

| # | Criterion | Status |
|---|---|---|
| 1 | Upload PDF/XLSX/XLS/DOCX package and process it | Met (API tests, browser check) |
| 2 | Classify into the 7 document types | Met on synthetic data (1.00 held-out, rules-only); scanned PDFs flagged, not guessed |
| 3 | Extract structured data with source page and confidence | Met on tuned layouts; **not met on unseen layouts** (drawing 0.00, inspection 0.49) |
| 4 | Cross-document consistency (part no., revision, material, special flags, PFD vs PFMEA) | Rules built and found every planted defect on dev; held-out 2 of 5 consistency defects found |
| 5 | Drawing vs inspection with exact tolerance maths, all samples, not-checked items | Built and unit tested (doc example 20.08 vs 19.95-20.05 = +0.03 High); held-out blocked by extraction |
| 6 | PFMEA vs Control Plan gaps, severity priority | Built and unit tested (doc example S=8 gap = High); held-out 0/2 |
| 7 | Evidence-backed findings, explanations, PDF report | Met on all findings that exist; coverage 0.76 held-out because of "comparison not possible" |
| 8 | No approval/rejection, exclusions respected | Met (status is only "Engineering review required" / "No issues detected"; disclaimer on every screen and report) |

## What would change these numbers
1. An `OPENAI_API_KEY`, then `python eval/run_eval.py` without `--no-llm` to measure the LLM fallbacks.
2. A real PPAP package (blocked on JG deciding whether real data may be sent to the OpenAI API).
3. A fresh held-out set for any further extraction changes.
