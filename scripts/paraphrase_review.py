"""Summarise a paraphrased split for human review (reads data/<split>_para only; no API calls).

    python scripts/paraphrase_review.py --split dev  > /tmp/dev_review.md

Prints counts (accepted, reverted and why), how far the wording moved, how much template vocabulary survives,
and a seeded sample of original vs rewritten messages, always including messages from the planted ambiguous
threads (where a meaning change would matter most). A person should read the sample before trusting the set."""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from gen import paraphrase as pp  # noqa: E402

WORD = re.compile(r"[a-z']+")


def _own(body: str) -> str:
    return pp.split_body(body, {"disclaimer_marker": "-- ", "keep_lines_starting_with": ">"}).new_text


def _vocab_overlap(a: str, b: str) -> float:
    """Share of the original's distinct words that the rewrite still uses (1.0 = same vocabulary)."""
    wa, wb = set(WORD.findall(a.lower())), set(WORD.findall(b.lower()))
    return len(wa & wb) / len(wa) if wa else 1.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--samples", type=int, default=10)
    args = ap.parse_args()
    src, para = ROOT / "data" / args.split, ROOT / "data" / f"{args.split}_para"
    rep = json.loads((para / "paraphrase_report.json").read_text())
    summary, rows = rep["summary"], rep["messages"]
    ambiguous = {
        r["thread_id"] for r in csv.DictReader((src / "truth" / "stage_truth.csv").open()) if r["ambiguous"] == "1"
    }

    pairs, overlaps, sims = [], [], []
    for f in sorted((src / "threads").glob("*.json")):
        o, n = json.loads(f.read_text()), json.loads((para / "threads" / f.name).read_text())
        for mo, mn in zip(o["messages"], n["messages"], strict=True):
            if mo["body"] != mn["body"]:
                pairs.append((o["thread_id"], mo["id"], mo["direction"], _own(mo["body"]), _own(mn["body"])))
                overlaps.append(_vocab_overlap(_own(mo["body"]), _own(mn["body"])))
                sims.append(pp.similarity(_own(mo["body"]), _own(mn["body"])))

    reverted = [r for r in rows if r.get("status", "").startswith("reverted")]
    why = Counter(p.split(":")[0].split(" (")[0] for r in reverted for p in r.get("problems", [r.get("judge_note", "")]))
    print(f"# Paraphrase review: {args.split} (SYNTHETIC)\n")
    print(f"Model `{summary['model']}`, temperature {summary['temperature']}, prompts in `config/paraphrase.yaml` "
          "(separate from the engine's). Cost "
          f"${summary['cost_usd']}, {summary['seconds']} s, {summary['llm_calls_billed']} billed calls.\n")
    print("| Measure | Value |\n|---|---|")
    print(f"| Threads / messages | {summary['threads']} / {summary['messages']} |")
    print(f"| Messages with new wording | {len(pairs)} |")
    print(f"| Kept original (failed the automatic gate twice) | {sum(r['status']=='reverted_checks' for r in rows)} |")
    print(f"| Kept original (judge: meaning changed) | {sum(r['status']=='reverted_judge' for r in rows)} |")
    if sims:
        print(f"| Mean / median similarity to the template text (0-100, lower = more different) | "
              f"{sum(sims)/len(sims):.1f} / {sorted(sims)[len(sims)//2]:.1f} |")
        print(f"| Mean share of the template's distinct words still used | {sum(overlaps)/len(overlaps):.0%} |")
        print(f"| Messages still above 80 similarity | {sum(s > 80 for s in sims)} |")
    print()
    if why:
        print("Why messages were reverted:\n")
        for k, v in why.most_common():
            print(f"- {v} x {k}")
        print()
    rng = random.Random(f"review:{args.split}")
    amb = [p for p in pairs if p[0] in ambiguous]
    rest = [p for p in pairs if p[0] not in ambiguous]
    pick = rng.sample(amb, min(len(amb), max(3, args.samples // 3))) + rng.sample(
        rest, min(len(rest), args.samples - min(len(amb), max(3, args.samples // 3)))
    )
    print("## Sample to read (original, then rewrite)\n")
    print("Tick each one: same meaning? same level of commitment or hesitation? natural English?\n")
    for tid, mid, direction, a, b in pick:
        tag = " **(planted ambiguous thread)**" if tid in ambiguous else ""
        print(f"### {mid} ({direction}){tag}  similarity {pp.similarity(a, b):.0f}\n")
        print("- Original: " + a.replace("\n", " / "))
        print("- Rewrite:  " + b.replace("\n", " / ") + "\n")
        print("- [ ] same meaning   [ ] natural   reviewer notes: \n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
