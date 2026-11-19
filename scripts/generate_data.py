"""Example synthetic data generator (template).

TODO: a real POC replaces the record schema, the anomaly types and the noise below.
Run with `make data`. Output is deterministic (fixed seed).
"""

import json
import random
from pathlib import Path

SEED = 42
N_RECORDS = 50
ANOMALY_RATE = 0.20
DEV_FRACTION = 0.70
ANOMALY_TYPES = ["inflated_amount", "missing_field"]

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

VENDORS = ["Acme Supply", "Birch & Co", "Cobalt Ltd", "Delta Works", "Evergreen Inc"]


def make_record(rng: random.Random, idx: int) -> dict:
    # TODO: replace with realistic records for the POC domain.
    return {
        "id": f"rec-{idx:04d}",
        "vendor": rng.choice(VENDORS),
        "quantity": rng.randint(1, 20),
        "unit_price": round(rng.uniform(5, 100), 2),
        "currency": "USD",
    }


def finalize(rec: dict) -> dict:
    rec["total"] = round(rec["quantity"] * rec["unit_price"], 2)
    return rec


def plant_anomaly(rng: random.Random, rec: dict, kind: str) -> dict:
    # TODO: replace with the target cases from poc/poc_brief.md.
    if kind == "inflated_amount":
        rec["total"] = round(rec["total"] * rng.uniform(1.3, 2.0), 2)
    elif kind == "missing_field":
        rec["vendor"] = None
    return rec


def main() -> None:
    rng = random.Random(SEED)
    n_anom = round(N_RECORDS * ANOMALY_RATE)
    anomalous = set(rng.sample(range(N_RECORDS), n_anom))

    records, truth = [], {}
    for i in range(N_RECORDS):
        rec = finalize(make_record(rng, i))
        kind = None
        if i in anomalous:
            kind = rng.choice(ANOMALY_TYPES)
            rec = plant_anomaly(rng, rec, kind)
        records.append(rec)
        truth[rec["id"]] = {"is_anomaly": kind is not None, "type": kind}

    rng.shuffle(records)
    cut = int(len(records) * DEV_FRACTION)
    splits = {"dev": records[:cut], "test": records[cut:]}

    for name, recs in splits.items():
        out = DATA / name
        out.mkdir(parents=True, exist_ok=True)
        for old in out.glob("*.json"):
            old.unlink()
        for rec in recs:
            (out / f"{rec['id']}.json").write_text(json.dumps(rec, indent=2))
    (DATA / "ground_truth.json").write_text(json.dumps(truth, indent=2))
    print(f"Wrote {len(splits['dev'])} dev and {len(splits['test'])} test records, {n_anom} anomalies.")


if __name__ == "__main__":
    main()
