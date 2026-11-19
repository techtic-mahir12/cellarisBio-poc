"""Run the pipeline on data/test only and score it against ground truth. Use `make eval`."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from metrics import per_type_breakdown, precision_recall_f1  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TEST_DIR = ROOT / "data" / "test"
TRUTH_FILE = ROOT / "data" / "ground_truth.json"
RESULTS_FILE = ROOT / "eval" / "results.json"


def predict(record: dict) -> bool:
    """TODO: replace with the real pipeline. Must not read ground truth.

    Placeholder rule: flag a record if a field is missing or total != quantity * unit_price.
    """
    if any(v is None for v in record.values()):
        return True
    return abs(record["total"] - record["quantity"] * record["unit_price"]) > 0.01


def main() -> None:
    truth = json.loads(TRUTH_FILE.read_text())
    records = [json.loads(p.read_text()) for p in sorted(TEST_DIR.glob("*.json"))]
    if not records:
        raise SystemExit("No records in data/test. Run `make data` first.")

    pred_flags = [predict(r) for r in records]
    true_flags = [truth[r["id"]]["is_anomaly"] for r in records]
    true_types = [truth[r["id"]]["type"] for r in records]

    overall = precision_recall_f1(pred_flags, true_flags)
    by_type = per_type_breakdown(pred_flags, true_types)

    results = {"data_source": "SYNTHETIC", "n_items": len(records), "overall": overall, "by_type": by_type}
    RESULTS_FILE.write_text(json.dumps(results, indent=2))

    print(f"Eval on data/test ({len(records)} items)  [data_source: SYNTHETIC]")
    print(f"{'metric':<12}{'value':>8}")
    for k in ("precision", "recall", "f1"):
        print(f"{k:<12}{overall[k]:>8.2f}")
    print(f"\n{'anomaly type':<18}{'caught':>8}{'total':>7}{'recall':>8}")
    for kind, s in by_type.items():
        print(f"{kind:<18}{s['caught']:>8}{s['total']:>7}{s['recall']:>8.2f}")


if __name__ == "__main__":
    main()
