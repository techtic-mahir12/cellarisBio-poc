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

## Acceptance criteria 1-8 (wording from section 7 of JG's PoC Development Plan)
Status below is the **current** state (after the OpenAI update further down), all on SYNTHETIC controlled test
cases, as section 7 asks ("Use controlled test cases to verify the validation engine"). The gpt-4o numbers are
from `data/test`, which was used to find the fixes and is therefore no longer held-out (see disclosure below).
None of these have been checked on a real supplier package (blocker a).

| # | Section 7 criterion | Status | Evidence |
|---|---|---|---|
| 1 | The user can upload one supplier PPAP package. | Met | `test_api.py` upload tests; browser check (`poc/demo_dashboard.png`). PDF, XLSX, XLS, DOCX, plus `.json` manual drawing spec |
| 2 | The system correctly classifies the major document types. | Met (synthetic) | classification 1.00 on test and dev, rules-only and gpt-4o; scanned PDFs flagged for manual review, not guessed |
| 3 | The system extracts the relevant technical information. | Met with gpt-4o (synthetic); **partly met rules-only** | gpt-4o test: header, drawing, inspection, PFMEA, CP, PFD all 1.00. Rules-only on unseen layouts: drawing 0.00, inspection 0.49 |
| 4 | The system identifies an intentional part/revision mismatch in a test case. | Met (synthetic) | part/revision mismatch recall and precision 1.00 (gpt-4o test and dev); unit test of the doc example ABC-100 rev B vs A |
| 5 | The system identifies an intentionally out-of-tolerance measurement. | Met (synthetic) | out-of-tolerance recall and precision 1.00; unit test of the doc example 20.08 vs 19.95-20.05 = +0.03, Decimal maths |
| 6 | The system identifies a deliberately unmatched PFMEA failure mode or control. | Met (synthetic) | FMEA/CP gap recall and precision 1.00 with gpt-4o; unit test of the doc example (S=8, no CP control = High) |
| 7 | Each finding contains supporting document evidence. | Met | evidence coverage 1.00 (document name + page on every finding) |
| 8 | The system generates a downloadable technical review report. | Met | report generated for every package; `test_findings_and_report_endpoints`; Download Report button checked in the browser |

Section 8 exclusions are respected: no approval or rejection (status is only "Engineering review required" /
"No issues detected", disclaimer on every screen and report), no Cp/Cpk, MSA, CAD interpretation, ERP or users.

## What would change these numbers
1. An `OPENAI_API_KEY`, then `python eval/run_eval.py` without `--no-llm` to measure the LLM fallbacks.
2. A real PPAP package (blocked on JG deciding whether real data may be sent to the OpenAI API).
3. A fresh held-out set for any further extraction changes.

---

# Update: OpenAI (gpt-4o) fallbacks measured, extraction fixes (all SYNTHETIC)

**Disclosure: the existing held-out test set (`data/test`, test-01..06) was used to find these problems.** Every
fix below targets a root cause first seen in the gpt-4o test run, so `data/test` is **no longer held-out**. The
"after" test numbers show the fixes work on these packages. They are not an independent estimate of accuracy on new
layouts; that needs a fresh, unseen set. Each fix has a regression test built from a small generated file, not
from `data/test`, and dev was re-checked for regressions.

## Root causes and fixes
| # | Problem seen | Root cause | Fix | Regression test |
|---|---|---|---|---|
| 1 | 3x "LLM column mapping failed" | gpt-4o returned unquoted values (`"1": characteristic_id`) inside a ```json fence | OpenAI JSON mode (`response_format=json_object`), fence-tolerant parser, schema hint shows quoted values, `temperature=0` | `test_extraction_regressions.py` (JSON tests) |
| 2 | Inspection PDF `test02_05.pdf` unreadable | pdfplumber's text strategy cut words across columns (`'Feature N' \| 'ame'`) | Borderless tables rebuilt from word positions (gap-based cells, wrapped header cells joined); thresholds in `config/header_map.yaml` (`pdf_borderless`) | borderless PDF tests |
| 3 | `PFMEA_HJK-5501.xlsx` 0/14 rows | "Current Detection" (control text) taken as the detection rating | Rating columns must contain 1-10 numbers; text under a detection header becomes the detection control | `test_detection_control_text_is_not_read_as_the_detection_rating` |
| 4 | 1-in-25 out-of-tolerance findings correct (precision 0.04) | gpt-4o labelled "Sample #" (sample numbers) as a measured-value column | In a long layout a "sample" label becomes the sample reference; prompt defines the two labels | `test_llm_sample_label_in_a_long_layout_becomes_the_sample_reference` |
| 5 | Failed extraction could surface as part defects | no plausibility check on values | If >= 80% of checked characteristics would fail at once, one "comparison not possible: likely misread" finding replaces the out-of-tolerance list | two tests in `test_rules.py` |
| 6 | 39 false PFMEA/Control Plan gaps | "Evaluation Technique" unmapped; rules found the table so the LLM was never asked | With the LLM on, only the header cells the rules left unmapped are sent to the LLM; rule-mapped columns are never changed | two tests in `test_extraction_regressions.py` |
| 7 | Planted special-flag defect "not found" | the finding existed, but drawing ID "2.0" did not normalise to C02 | `normalize_char_id`: "2.0" -> C02 ("2.1" stays distinct) | `test_normalize.py` |

## Before / after (test set, gpt-4o, 6 packages)
| Metric | Target | Before | After (2 identical runs) |
|---|---|---|---|
| LLM JSON failures | 0 | 3 | **0** |
| Header fields | 0.95 | 1.00 | 1.00 |
| Drawing characteristics | 0.95 | 1.00 | 1.00 |
| Inspection characteristics | 0.95 | 0.49 | **1.00** |
| PFMEA rows | none | 0.47 | **1.00** |
| Control Plan / PFD rows | none | 1.00 / 1.00 | 1.00 / 1.00 |
| Planted defects found | all | 8 of 9 | **9 of 9** (all types recall 1.00) |
| Precision per defect type | 0.95 | 0.08 to 1.00 | **1.00** for every type |
| Unexpected findings (on clean packages) | 0 | 63 (16) | **0 (0)** |
| Evidence coverage | 1.00 | 0.99 | 1.00 |
| Seconds per package / LLM calls | < 90 | 17.6 / 65 | 14.4-15.2 / 74 |

Rules-only on the test set (no LLM): PFMEA rows 0.47 -> 1.00 from fix 3; everything else unchanged (drawing 0.00,
inspection 0.49, 3 of 9 defects). **Without the LLM, unseen layouts still fail.**

Dev (14 packages): rules-only stays at 1.00 on every metric with 0 unexpected findings. A temporary rules-only
regression (inspection 0.93, from wrapped PDF header cells) was found and fixed during this work.

Raw files: `eval/results_test_llm_gpt4o.json` (before), `eval/results_test_llm_after_fix_run1.json` and `_run2.json`
(after), `eval/results_test_rules_after_fix.json`, `eval/results_dev_llm_before_fix.json` and `eval/results_dev_llm_after_fix.json`.

## Still true
- All data is synthetic; the 9 test defects are easy (+0.03 beyond a limit), and all packages share one part master.
- `data/test` is now tuned-on. A fresh held-out set (new layouts, new part master) is needed for an honest accuracy figure.
- The LLM explanation path is not scored by the eval, which uses templates.
- Real supplier data needs JG's decision on sending documents to OpenAI.
