# Demo script (about 8 minutes). Data is SYNTHETIC.

Say first: "Everything you will see is synthetic. The drawing input is a machine-readable specification table,
not a scanned or CAD drawing. Results stay synthetic until JG approves using real supplier data."

## Setup
```bash
make setup && make data
make dev            # backend :8000, frontend :5173
```
Open http://localhost:5173. Without `OPENAI_API_KEY` the tool runs rules-only (fine for this package).

## Scenario 1: a COMPLETE package with real issues found by comparing documents
1. Upload all 7 files from `data/dev/dev-02/`. Supplier "Meridian Metalworks", part XYZ-2040, project P-2041.
   Keep "synthetic" ticked. Click **Start PPAP Review**.
2. Review summary (step 2 of the step bar): a progress bar while documents are read, then the orange banner
   "Engineering review required" with the number of High findings. All six required documents have a green tick;
   every file shows what it was recognised as and how sure; a revision that differs from the others is shown in red
   in the Part / Rev. column. SYNTHETIC badge. Open **Not checked automatically (3)**: the GD&T position, the
   reference dimension and the basic dimension are listed with reasons and are never counted as passed.
3. Click **View findings** (or a count tile to open only that category). Priority boxes at the top can be clicked
   to filter. Two High findings; click one to see "What was found", "Recommended action" and the evidence table:
   - **Revision mismatch**: the inspection report was measured against Rev B while the drawing is Rev C. Expand it:
     document names, page numbers and the values on both sides.
   - **C11 Chamfer length**: 1 of 5 samples out of tolerance, 0.03 mm above the upper limit. Expand it: failing sample,
     the drawing limits and the pages. This number comes from Python `Decimal`, not the LLM.
4. Click **Download Report (PDF)**: PDF with header, SYNTHETIC banner, inventory, summary, findings, evidence and the
   disclaimer "AI-assisted review; not a PPAP approval".

## Scenario 2: unreadable document (optional)
Upload `data/dev/dev-07/` (scanned material certificate). The dashboard flags it "Not readable (scan?): manual
review" and raises one finding. It is never classified as "Other" and never guessed.

## Be upfront about limits
- Held-out synthetic scores are below target for unseen table layouts (see `eval_report.md`); the LLM fallback is untested.
- Required documents, risk thresholds and special-characteristic markers are pending JG confirmation.
- No OCR, no CAD, no Cp/Cpk, no MSA, no approval decision.
