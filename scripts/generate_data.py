"""Synthetic PPAP package generator for the JG Automotive POC. Run with `make data`.

Builds 8 DEV and 6 TEST packages (fixed seeds, deterministic) into data/dev/<id>/ and data/test/<id>/,
with ground truth (including every planted defect) in data/ground_truth.json.
All of it is SYNTHETIC. Specs and defects come from a fixed part master (scripts/ppapgen/master.py),
never from anything the pipeline computes.
"""

import json
import shutil
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import yaml  # noqa: E402
from ppapgen import styles  # noqa: E402
from ppapgen.build import build_package  # noqa: E402
from ppapgen.packages import DEV, TEST  # noqa: E402

from app.tables import norm_header as norm  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def _json_default(o):
    if isinstance(o, Decimal):
        return str(o)
    raise TypeError(type(o))


def header_overlap(split: list[dict]) -> tuple[int, int, list[str]]:
    """How many header strings used by these packages appear verbatim in config/header_map.yaml."""
    cfg = yaml.safe_load((ROOT / "config" / "header_map.yaml").read_text(encoding="utf-8"))
    known = set()
    for table in cfg["tables"].values():
        for syns in table.values():
            known |= {s.lower() for s in syns}
    headers: set[str] = set()
    for spec in split:
        headers |= {h for _, h in styles.DRAWING[spec["draw"]]["cols"]}
        headers |= {h for _, h in styles.PFMEA[spec["pfmea"]]["cols"]}
        headers |= {h for _, h in styles.CONTROL_PLAN[spec["cp"]]["cols"]}
        headers |= set(styles.INSPECTION[spec["insp"]]["cols"])
    covered = {h for h in headers if norm(h) in {norm(k) for k in known}}
    return len(covered), len(headers), sorted(headers - covered)


def main() -> None:
    truth: dict[str, dict] = {}
    for split_name, specs in (("dev", DEV), ("test", TEST)):
        out = DATA / split_name
        out.mkdir(parents=True, exist_ok=True)
        for child in out.iterdir():
            if child.is_dir():
                shutil.rmtree(child)
        for spec in specs:
            truth[spec["pid"]] = build_package(spec, out / spec["pid"])
            n_def = len(truth[spec["pid"]]["defects"])
            n_docs = len(truth[spec["pid"]]["documents"])
            print(f"  {spec['pid']}: {n_docs} documents, {n_def} planted defect(s)")
    text = json.dumps(truth, indent=1, default=_json_default)
    (DATA / "ground_truth.json").write_text(text, encoding="utf-8")
    for name, specs in (("dev", DEV), ("test", TEST)):
        hit, total, missing = header_overlap(specs)
        print(f"{name}: {hit}/{total} distinct table headers appear verbatim in config/header_map.yaml")
        if name == "test":
            print("  not covered by config (the pipeline must generalise or fall back to the LLM):")
            print("   " + "; ".join(missing))
    print(f"Wrote {len(DEV)} dev and {len(TEST)} test packages (SYNTHETIC) and data/ground_truth.json")


if __name__ == "__main__":
    main()
