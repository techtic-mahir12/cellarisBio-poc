# Data Spec

**All data in this POC is SYNTHETIC.** No real JG Automotive or supplier document has been used.
Generator: `make data` (`scripts/generate_data.py`, helpers in `scripts/ppapgen/`). Fixed seeds, so the
output is identical on every run. Generated files are git-ignored (`data/dev/*`, `data/test/*`,
`data/ground_truth.json`) and rebuilt by `make data`.

## Schema

One package = one supplier PPAP submission of 7 documents:

| Role | Doc type | Formats used | Contents |
|------|----------|--------------|----------|
| drawing | engineering_drawing | PDF (page 1 title block, page 2 characteristic table) | 12 characteristics: part number, revision, material, tolerance styles below |
| pfd | process_flow_diagram | PDF (table, or text lines) | 6 steps (receiving ... packing) |
| pfmea | pfmea | XLSX, XLS, DOCX | ~14 rows: step, failure mode, effect, S/O/D, controls, characteristic ref (some styles) |
| cp | control_plan | XLSX, XLS, PDF | ~14 rows: step, characteristic, spec, technique, sample size, frequency, control method, reaction plan |
| inspection | dimensional_inspection_report | XLSX, XLS, PDF | per characteristic, **5 samples each with a sample reference** (wide or long layout) |
| mtr | material_test_report | PDF (one is image-only) | material specification, heat number, chemistry, mechanicals |
| support | other | DOCX | PSW cover sheet (dev), packaging spec or approval letter (test) |

Characteristic catalog (`scripts/ppapgen/master.py`): outer diameter, bore diameter, overall length,
cross-hole diameter, groove width, wall thickness, surface roughness Ra, position of cross hole, shoulder
length, hole spacing, chamfer length, thread length. Nominals vary per package (seeded).

**Tolerance styles on the drawing:** nominal ± symmetric, nominal + upper / - lower (asymmetric),
limit dimensions (19.95 / 20.05), one-sided max (Ra) and min (wall thickness), reference dimension
`(35.0)`, basic dimension `50.00 BASIC`, and a GD&T callout (`POS ⌀ 0.10 A B`). The last three are
`not_checkable` in the pipeline, with a reason.

**Special-characteristic markers:** diamond symbol ◆/♦ in a column, `SC`/`CC` class column, diamond
prefix inside the name cell, `Y`/`N` flag, words (`Critical`/`Significant`). Variants are listed in
`config/special_characteristics.yaml`.

**Noise:** part number written `ABC-100` / `ABC 100` / `abc-100`; revision `B` / `Rev. B` / `REV-B` /
`02`; header block placed several rows down a sheet; inch-unit inspection reports (values converted to
inches, 5 decimals); boundary samples exactly on the upper limit in clean packages; blank cells;
characteristic names reworded between PFMEA and Control Plan (`Bore diameter` vs `Bore dia.`); some
packages use opaque file names (`test02_03.xlsx`) so the file name does not give the type away.

**Image-only PDF:** `dev-07` and `test-04` have a scanned-style (rasterised, no text layer) material test
report. Expected pipeline result: status `no_text_extracted`, no document type, "manual review".

## Real vs synthetic
Everything is synthetic. Real data is needed for: real drawing layouts (ballooned PDFs, scans), real
supplier spreadsheets (merged cells, logos, multiple sheets), real wording, and domain validation of
risk criteria. See `blockers.md`. No real client data may be used until the API-use question (blockers b)
and security sign-off are resolved.

## Generator
- Independent reference: a fixed part master (catalog + seeded draws). Defects are planted against its
  limits, never against a statistic of the generated data.
- Planted defect types (all in `data/ground_truth.json` under `defects`, with the document role and values):
  `part_number_mismatch`, `revision_mismatch` (doc example: drawing B vs inspection A), `material_mismatch`,
  `out_of_tolerance` (a sample 0.03 beyond a limit, e.g. 20.08 against 19.95-20.05), `missing_characteristic`
  (in the drawing, absent from the inspection report), `special_char_inconsistent`, `fmea_cp_gap`
  (highest-severity PFMEA failure mode with its control-plan row removed), `weak_control` (control-plan row
  with no technique and no frequency), `pfd_pfmea_gap` (process step 40 in the flow but not in the PFMEA).
- The supplier's own "Result" column in inspection reports always says `OK`, even for the planted
  out-of-tolerance sample (so the tool cannot lean on the supplier's verdict).
- 4 of 14 packages are clean (no defects) to measure false positives; clean packages still contain
  formatting noise and an on-the-limit sample, which a correct tool must not flag.

## Splits
| Split | Packages | Drawing styles | Inspection styles / formats | Notes |
|-------|----------|----------------|-----------------------------|-------|
| `data/dev/` (tuning) | dev-01 ... dev-08 | A, B, C | wide + long XLSX only | headers: `Char ID`, `Nominal`, `Upper Tol`, `S1..S5`, `Sample 1..5` ... |
| `data/test/` (held out) | test-01 ... test-06 | X, Y, Z | XLS wide, PDF wide (borderless), PDF long, XLS long, XLSX long with offset header, XLSX wide `Specimen 1..5` | different headers (`Balloon`, `Plus Tol.`, `Requirement`, `Item #`, `Bubble`, `Piece No.`, `Issue`, ...), PFMEA/CP in XLS/DOCX/PDF, process flow as text lines, opaque file names |

`make data` prints how many distinct test table headers appear verbatim in `config/header_map.yaml`
(currently 46 of 70). The config was written from AIAG terminology and the dev wording before the test
styles existed, and is not tuned on test. The remaining test headers must be handled by generalisation or
the LLM column-mapping fallback.

Never tune prompts, thresholds or config on `data/test/`. One generator fix was made after the first test
run: style X's drawing lacked a unit column although the truth stated a unit for the Ra row (truth not
derivable from the document); a `Units` column was added. No pipeline code or config changed because of it.

## Ground truth
`data/ground_truth.json`, keyed by package id. Per package: normalised part number / revision / material;
`documents` (file name -> role, doc type, status, header values as written, normalised); `drawing`
(characteristic id, name, kind, nominal, tolerances, limits, unit, special); `inspection` (per
characteristic: unit, samples keyed by sample reference); `pfmea`, `control_plan`, `process_steps` rows;
`defects` (type, document role and values); `chars_master`. The pipeline never reads this file.

## Independent review (data-reviewer) and known limitations
Ground truth was checked against the actual files for 8 packages: every planted defect is present, clean packages
are clean (inch packages are in tolerance after conversion). Fixed after the review: material test reports now
carry material-appropriate chemistry/mechanicals; heat numbers no longer reveal the split; supporting-document
file names match their content; the truth records which documents have a special-characteristic column
(`special_marker_columns`), because a missing column cannot be compared.

Still open (recorded, not fixed in Part 1):
- Template sameness: every part is the same "shaft" with the same 12 characteristics and 6 process steps; only
  numbers, wording and layout vary. Real packages will be messier (multi-sheet, merged cells, cover pages).
- Defects are easy: out-of-tolerance is always +0.03 above a limit on sample 1-2 of a bilateral/limit
  characteristic; header mismatches are always in the inspection report; `weak_control` is a blank cell.
  Part 2 should add below-limit, one-sided and larger/smaller deviations.
- Scanned PDFs are clean rasterisations (no skew, noise or stamps); only one in dev and one in test.
- Inch reports keep a metric "Spec" column next to unit "in".
- Document titles are identical across dev and test, so classification is easy; PFMEA failure-mode wording is templated.
- Generator and truth share one code path, and the same author wrote the generator and the parser: scores are
  an optimistic, synthetic-only signal.
