"""Bundle the synthetic test packages into one ZIP that users can download from the Upload screen.

Run with `make test-zip` (after `make data`). Writes data/test_data.zip: data/test/<package>/ files plus a
README.txt with what to type on the Upload screen and which findings each package should produce.
Lock files and hidden files are skipped. All content is SYNTHETIC.
"""

import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEST_DIR = ROOT / "data" / "test"
GROUND_TRUTH = ROOT / "data" / "ground_truth.json"
OUT = ROOT / "data" / "test_data.zip"

DEFECT_TEXT = {
    "part_number_mismatch": "Part number mismatch between documents",
    "revision_mismatch": "Revision mismatch between documents",
    "material_mismatch": "Material mismatch between documents",
    "out_of_tolerance": "Measurement out of drawing tolerance",
    "missing_characteristic": "Drawing characteristic missing from the inspection report",
    "special_char_inconsistent": "Special characteristic flagged differently between documents",
    "fmea_cp_gap": "PFMEA failure mode with no Control Plan control",
    "pfd_pfmea_gap": "Process step missing from the PFMEA",
    "weak_control": "Weak Control Plan control (missing method or frequency)",
}


def dashed(part: str) -> str:
    """Ground truth stores part numbers normalised (ABC100); documents show ABC-100."""
    m = re.fullmatch(r"([A-Z]+)(\d+)", part)
    return f"{m.group(1)}-{m.group(2)}" if m else part


def readme(truth: dict) -> str:
    lines = [
        "PPAP Technical Validation Assistant - test data (SYNTHETIC)",
        "=" * 60,
        "",
        "Six invented supplier PPAP packages for trying the tool. No real supplier data.",
        "",
        "How to use:",
        "  1. Unzip. Each folder test-01 ... test-06 is one PPAP package.",
        "  2. On the Upload screen type the supplier name and part number below.",
        "     Project reference is free text (e.g. TEST-01).",
        "  3. Select ALL files of one folder and click Start PPAP Review.",
        "  4. Compare the findings with 'Expected findings' below.",
        "",
    ]
    for pkg in sorted(p.name for p in TEST_DIR.iterdir() if p.is_dir()):
        t = truth.get(pkg, {})
        defects = [DEFECT_TEXT.get(d["type"], d["type"]) for d in t.get("defects", [])]
        unreadable = [f for f, d in t.get("documents", {}).items() if d.get("status") == "no_text_extracted"]
        if unreadable:
            defects.append(f"Unreadable (scanned) file flagged for manual review: {', '.join(unreadable)}")
        lines += [
            f"{pkg}",
            f"  Supplier name : {t.get('supplier', '?')}",
            f"  Part number   : {dashed(t.get('part_number', '?'))}   (revision {t.get('revision', '?')})",
            "  Expected findings:",
            *[f"    - {d}" for d in defects or ["None: clean package, expect 'No issues detected'"]],
            "",
        ]
    return "\n".join(lines)


def main() -> int:
    if not TEST_DIR.is_dir() or not GROUND_TRUTH.is_file():
        print("data/test or data/ground_truth.json missing: run `make data` first")
        return 1
    truth = json.loads(GROUND_TRUTH.read_text(encoding="utf-8"))
    count = 0
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("test_data/README.txt", readme(truth))
        for f in sorted(TEST_DIR.rglob("*")):
            if f.is_file() and not f.name.startswith((".", "~")):
                z.write(f, Path("test_data") / f.relative_to(TEST_DIR))
                count += 1
    print(f"Wrote {OUT.relative_to(ROOT)} ({count} documents, {OUT.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
