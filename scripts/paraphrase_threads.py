"""Paraphrase every thread of a split with an LLM prompt that is separate from the engine's (inflation guard).

    python scripts/paraphrase_threads.py --split dev        # writes data/dev_para/
    python scripts/paraphrase_threads.py --split test       # writes data/test_para/
    python scripts/paraphrase_threads.py --split dev --limit 3 --out /tmp/x   # trial on 3 threads

What it does, per thread: (1) one rewrite call, (2) the automatic gate (scripts/gen/paraphrase.py) with one retry
that lists the failed checks, (3) one judge call that compares original and rewrite for business meaning.
A message that fails the gate twice or is judged to have changed meaning keeps its ORIGINAL text, so the scenario's
stage truth (stage_truth.csv, copied unchanged) stays valid. Everything else in the split is copied as is.
Outputs are cached by request hash under <out>/_cache, so a rerun does not re-bill. SYNTHETIC data only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from gen import paraphrase as pp  # noqa: E402


def _dotenv(key: str) -> str:
    f = ROOT / ".env"
    for line in f.read_text().splitlines() if f.exists() else []:
        if line.strip().startswith(f"{key}="):
            return line.split("=", 1)[1].strip()
    return ""


class Llm:
    """Thin OpenAI wrapper with a request-hash cache and token accounting (this script only)."""

    def __init__(self, cfg: dict, cache_dir: Path) -> None:
        from openai import OpenAI

        key = os.environ.get("OPENAI_API_KEY") or _dotenv("OPENAI_API_KEY")
        if not key:
            raise SystemExit("OPENAI_API_KEY is not set (.env). Paraphrasing needs the LLM.")
        self.client = OpenAI(api_key=key)
        self.model = cfg.get("model") or os.environ.get("LLM_MODEL") or _dotenv("LLM_MODEL") or "gpt-4o"
        self.cfg = cfg
        self.cache = cache_dir
        self.cache.mkdir(parents=True, exist_ok=True)
        self.tokens_in = self.tokens_out = self.calls = self.cached = 0
        self.lock = threading.Lock()

    def json_call(self, system: str, user: str, seed: int, temperature: float) -> dict:
        key = hashlib.sha256(json.dumps([self.model, system, user, seed, temperature]).encode()).hexdigest()
        f = self.cache / f"{key}.json"
        if f.exists():
            self.cached += 1
            return json.loads(f.read_text())
        last: Exception | None = None
        for attempt in range(4):
            try:
                r = self.client.chat.completions.create(
                    model=self.model,
                    temperature=temperature,
                    max_tokens=int(self.cfg.get("max_tokens", 4096)),
                    seed=seed,
                    response_format={"type": "json_object"},
                    messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                )
                with self.lock:
                    self.calls += 1
                    self.tokens_in += r.usage.prompt_tokens
                    self.tokens_out += r.usage.completion_tokens
                out = json.loads(r.choices[0].message.content or "{}")
                f.write_text(json.dumps(out, ensure_ascii=False))
                return out
            except Exception as exc:  # noqa: BLE001 - API and JSON errors alike are retried
                last = exc
                time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"LLM call failed after retries: {last}")

    def cost(self) -> float:
        p = self.cfg.get("prices", {})
        cost_in = self.tokens_in / 1e6 * p.get("input_per_mtok", 0)
        return cost_in + self.tokens_out / 1e6 * p.get("output_per_mtok", 0)


def _msgs_payload(thread: dict, ids: set[str] | None = None) -> list[dict]:
    return [
        {
            "id": m["id"],
            "direction": m["direction"],
            "automated": m.get("automated", False),
            "from": m["from"],
            "body": m["body"],
        }
        for m in thread["messages"]
        if ids is None or m["id"] in ids
    ]


def rewrite_thread(llm: Llm, cfg: dict, thread: dict, seed: int) -> tuple[dict[str, str], dict[str, dict]]:
    """Returns ({message id: accepted rewrite}, {message id: report row}) for one thread."""
    checks, ptxt = cfg["checks"], cfg["paraphrase"]
    system = ptxt["system"] + "\nJSON shape: " + ptxt["schema_hint"]
    temp = float(cfg.get("temperature", 0.9))
    originals = {m["id"]: m["body"] for m in thread["messages"]}
    head = {"thread_id": thread["thread_id"], "subject": thread.get("subject", "")}
    got: dict[str, str] = {}
    report: dict[str, dict] = {}

    def ask(ids: set[str], errors: dict[str, list[str]] | None) -> dict[str, Any]:
        payload = {**head, "messages": _msgs_payload(thread, ids)}
        if errors:
            payload["previous_attempt_failed"] = errors  # message id -> the checks the last rewrite failed
        out = llm.json_call(system, json.dumps(payload, ensure_ascii=False), seed, temp)
        return {m.get("id"): m.get("body") for m in out.get("messages", []) if isinstance(m, dict)}

    pending, errors = set(originals), None
    for attempt in (1, 2):
        bodies = ask(pending, errors)
        errors = {}
        for mid in sorted(pending):
            probs = pp.check_rewrite(originals[mid], bodies.get(mid), checks)
            if probs:
                errors[mid] = probs
            else:
                got[mid] = bodies[mid]
                report[mid] = {"status": "paraphrased", "attempts": attempt}
        pending = set(errors)
        if not pending:
            break
    for mid, probs in (errors or {}).items():
        report[mid] = {"status": "reverted_checks", "attempts": 2, "problems": probs}

    if got:  # meaning judge: a different prompt, one call per thread
        jt = cfg["judge"]
        payload = {
            **head,
            "pairs": [{"id": mid, "original": originals[mid], "rewrite": got[mid]} for mid in sorted(got)],
        }
        judge_system = jt["system"] + "\nJSON shape: " + jt["schema_hint"]
        out = llm.json_call(judge_system, json.dumps(payload, ensure_ascii=False), 0, 0.0)
        verdicts = {v.get("id"): v for v in out.get("verdicts", []) if isinstance(v, dict)}
        for mid in sorted(got):
            v = verdicts.get(mid)
            if v is None or v.get("preserved") is not True:
                report[mid] = {
                    "status": "reverted_judge",
                    "judge_note": (v or {}).get("changed") or "no verdict returned",
                }
                got.pop(mid)
    for mid in got:
        report[mid]["similarity"] = round(pp.own_text_similarity(originals[mid], got[mid], checks), 1)
    return got, report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--limit", type=int, default=0, help="paraphrase only the first N threads (trial)")
    ap.add_argument("--out", help="output dataset folder (default data/<split>_para)")
    args = ap.parse_args()
    cfg = yaml.safe_load((ROOT / "config" / "paraphrase.yaml").read_text())
    src = ROOT / "data" / args.split
    out = Path(args.out) if args.out else ROOT / "data" / f"{args.split}_para"
    if not (src / "threads").exists():
        print(f"{src}/threads missing. Run `make data` first.", file=sys.stderr)
        return 2

    llm = Llm(cfg, out / "_cache")
    files = sorted((src / "threads").glob("*.json"))
    todo = files[: args.limit] if args.limit else files
    seed0 = int(cfg.get("seed_base", 0)) + (0 if args.split == "dev" else 1000)

    def work(i_f: tuple[int, Path]) -> tuple[Path, dict, dict[str, str], dict[str, dict]]:
        i, f = i_f
        thread = json.loads(f.read_text())
        got, rep = rewrite_thread(llm, cfg, thread, seed0 + i)
        return f, thread, got, rep

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=int(cfg.get("parallel_calls", 6))) as pool:
        results = list(pool.map(work, enumerate(todo)))

    # Assemble the dataset: everything copied as is, threads rewritten, a report beside them.
    shutil.copytree(src, out, dirs_exist_ok=True, ignore=shutil.ignore_patterns("threads", "_cache"))
    (out / "threads").mkdir(parents=True, exist_ok=True)
    for f in files:
        shutil.copyfile(f, out / "threads" / f.name)  # untouched threads (when --limit is used)
    per_msg: list[dict] = []
    for f, thread, got, rep in results:
        for m in thread["messages"]:
            if m["id"] in got:
                m["body"] = got[m["id"]]
            per_msg.append({"thread_id": thread["thread_id"], "id": m["id"], **rep.get(m["id"], {})})
        (out / "threads" / f.name).write_text(json.dumps(thread, indent=1, ensure_ascii=False) + "\n")
    meta = json.loads((src / "meta.json").read_text())
    meta.update({"paraphrased_from": args.split, "paraphrase_threads": len(todo), "data_source": "SYNTHETIC"})
    (out / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")

    counts: dict[str, int] = {}
    for r in per_msg:
        counts[r.get("status", "not_processed")] = counts.get(r.get("status", "not_processed"), 0) + 1
    sims = [r["similarity"] for r in per_msg if "similarity" in r]
    summary = {
        "data_source": "SYNTHETIC",
        "source_split": args.split,
        "model": llm.model,
        "temperature": cfg.get("temperature"),
        "threads": len(todo),
        "messages": len(per_msg),
        "status_counts": counts,
        "mean_similarity_of_paraphrased": round(sum(sims) / len(sims), 1) if sims else None,
        "llm_calls_billed": llm.calls,
        "llm_calls_from_cache": llm.cached,
        "tokens_in": llm.tokens_in,
        "tokens_out": llm.tokens_out,
        "cost_usd": round(llm.cost(), 4),
        "seconds": round(time.perf_counter() - t0, 1),
        "prompts": "config/paraphrase.yaml (separate from config/stages.yaml and config/drafting.yaml)",
    }
    (out / "paraphrase_report.json").write_text(
        json.dumps({"summary": summary, "messages": per_msg}, indent=1, ensure_ascii=False) + "\n"
    )
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
