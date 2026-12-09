"""Run the real pipeline on a data split and score it against ground truth. Use `make eval`.

    python eval/run_eval.py                 # held-out data/test (the number to report)
    python eval/run_eval.py --split dev     # tuning data only
    python eval/run_eval.py --no-llm        # rules-only (no LLM calls)

All scores come from SYNTHETIC packages and are labelled that way everywhere.
The pipeline never reads ground_truth.json; this script compares afterwards.
"""

import argparse
import json
import sys
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from metrics import field_accuracy, precision_recall_f1  # noqa: E402

from app import llm, pipeline  # noqa: E402

TRUTH_FILE = ROOT / "data" / "ground_truth.json"
RESULTS_FILE = ROOT / "eval" / "results.json"

# Targets from poc/poc_brief.md. None = informational only.
TARGETS = {
    "classification_accuracy": 0.95,
    "header_field_accuracy": 0.95,
    "drawing_characteristic_accuracy": 0.95,
    "inspection_characteristic_accuracy": 0.95,
    "no_text_detection_recall": 1.0,
    "seconds_per_package": 90.0,
}


def _dec(x) -> Decimal | None:
    try:
        return None if x is None else Decimal(str(x))
    except InvalidOperation:
        return None


def _same(a, b) -> bool:
    da, db = _dec(a), _dec(b)
    return da == db if (da is not None or db is not None) else True


# --- scoring one package -----------------------------------------------------------------------


def score_classification(truth: dict, results: dict, misses: list) -> list[tuple[bool, bool]]:
    """[(correct, is_no_text_case)] per document."""
    out = []
    for fname, t in truth["documents"].items():
        r = results[fname]
        if t["status"] == "no_text_extracted":
            ok = r.status == "no_text_extracted" and r.doc_type is None
        else:
            ok = r.status == "ok" and r.doc_type is not None and r.doc_type.value == t["doc_type"]
        if not ok:
            got = r.doc_type.value if r.doc_type else r.status
            misses.append(f"classification: {fname} expected {t['doc_type'] or t['status']}, got {got}")
        out.append((ok, t["status"] == "no_text_extracted"))
    return out


def score_headers(truth: dict, results: dict, misses: list) -> tuple[list[dict], list[dict]]:
    pred_rows, truth_rows = [], []
    for fname, t in truth["documents"].items():
        if t["status"] != "ok":
            continue
        r = results[fname]
        fields = ["part_number", "revision"] + (["material"] if "material" in t else [])
        for f in fields:
            got = getattr(r, f)
            norm = got.normalized if got else None
            pred_rows.append({f: norm})
            truth_rows.append({f: t[f]})
            if norm != t[f]:
                misses.append(f"header: {fname} {f} expected {t[f]!r}, got {norm!r}")
    return pred_rows, truth_rows


def _match(by_id: dict, by_name: dict, tid: str, tname: str):
    return by_id.get(tid) or by_name.get(tname.lower())


def score_drawing(truth: dict, results: dict, misses: list) -> list[bool]:
    fname = truth["roles"]["drawing"]
    r = results[fname]
    by_id = {c.characteristic_id_norm: c for c in r.drawing_characteristics if c.characteristic_id_norm}
    by_name = {(c.name or "").lower(): c for c in r.drawing_characteristics}
    out = []
    for t in truth["drawing"]:
        c = _match(by_id, by_name, t["id"], t["name"])
        ok = c is not None and c.kind == t["kind"] and c.special.is_special == t["special"]
        bad = ""
        if ok and t["kind"] != "not_checkable":
            checks = {"nominal": c.nominal, "upper_tol": c.upper_tol, "lower_tol": c.lower_tol,
                      "lower_limit": c.lower_limit, "upper_limit": c.upper_limit}  # fmt: skip
            bad = next((k for k, v in checks.items() if not _same(v, t[k])), "")
            ok = not bad and c.unit == t["unit"]
            bad = bad or ("unit" if not ok else "")
        if not ok:
            why = "missing" if c is None else bad or ("kind" if c.kind != t["kind"] else "special flag")
            misses.append(f"drawing: {fname} {t['id']} {t['name']} ({why})")
        out.append(ok)
    return out


def score_inspection(truth: dict, results: dict, misses: list) -> tuple[list[bool], list[bool]]:
    fname = truth["roles"]["inspection"]
    r = results[fname]
    by_id = {c.characteristic_id_norm: c for c in r.inspection_results if c.characteristic_id_norm}
    by_name = {(c.name or "").lower(): c for c in r.inspection_results}
    ok_list, ref_list = [], []
    for cid, t in truth["inspection"].items():
        name = truth["chars_master"][cid]["name"]
        c = _match(by_id, by_name, cid, name)
        vals = list(t["samples"].values())
        ok = c is not None and len(c.samples) == len(vals) and c.unit == t["unit"]
        ok = ok and all(_same(s.value, v) for s, v in zip(c.samples, vals, strict=True))
        if not ok:
            why = "missing" if c is None else f"{len(c.samples)} samples / unit {c.unit}"
            misses.append(f"inspection: {fname} {cid} {name} ({why})")
        ok_list.append(ok)
        for s, ref in zip(c.samples if c else [], t["samples"], strict=False):
            ref_list.append(s.sample_ref == ref)
    return ok_list, ref_list


def _row_scores(pred_keys: list, truth_keys: list) -> tuple[int, int, int]:
    ps, ts = set(pred_keys), set(truth_keys)
    return len(ps & ts), len(ps), len(ts)


def score_rows(truth: dict, results: dict, misses: list) -> dict[str, tuple[int, int, int]]:
    out = {}
    r = results[truth["roles"]["pfmea"]]
    pred = [(p.step_no, (p.failure_mode or "").lower(), p.severity, p.occurrence, p.detection)
            for p in r.pfmea_rows]  # fmt: skip
    tru = [(p["step_no"], p["failure_mode"].lower(), p["severity"], p["occurrence"], p["detection"])
           for p in truth["pfmea"]]  # fmt: skip
    out["pfmea"] = _row_scores(pred, tru)
    r = results[truth["roles"]["cp"]]
    pred = [(c.step_no, (c.characteristic or "").lower(), c.frequency or None) for c in r.control_plan_rows]
    tru = [(c["step_no"], c["characteristic"].lower(), c["frequency"]) for c in truth["control_plan"]]
    out["control_plan"] = _row_scores(pred, tru)
    r = results[truth["roles"]["pfd"]]
    pred = [(s.step_no, (s.description or "").lower()) for s in r.process_steps]
    tru = [(s["step_no"], s["description"].lower()) for s in truth["process_steps"]]
    out["process_flow"] = _row_scores(pred, tru)
    role = {"pfmea": "pfmea", "control_plan": "cp", "process_flow": "pfd"}
    for name, (hit, _, total) in out.items():
        if hit < total:
            misses.append(f"rows: {name} in {truth['roles'][role[name]]}: {hit}/{total} rows exact")
    return out


def _ftype(f: dict) -> str:
    """missing_characteristic findings are one defect type whether or not the item is special."""
    return f["type"]


def _norm_text(x) -> str:
    return " ".join(str(x or "").lower().split())


def _defect_matches(d: dict, f: dict, truth: dict) -> bool:
    """True when finding f is the finding the planted defect d should produce (type and key)."""
    if f["type"] != d["type"]:
        return False
    k, t = f["facts"], d["type"]
    if t in ("out_of_tolerance", "missing_characteristic", "special_char_inconsistent"):
        return _norm_text(k.get("characteristic_id")) == _norm_text(d["cid"])
    if t in ("part_number_mismatch", "revision_mismatch", "material_mismatch"):
        return k.get("document") == truth["roles"][d["role"]]
    if t == "fmea_cp_gap":
        return _norm_text(k.get("failure_mode")) == _norm_text(d["failure_mode"])
    if t == "weak_control":
        fm = next((p["failure_mode"] for p in truth["pfmea"] if p["id"] == d["pfmea_id"]), None)
        return _norm_text(k.get("failure_mode")) == _norm_text(fm)
    if t == "pfd_pfmea_gap":
        return str(k.get("step_no")) == str(d["step_no"])
    return False


def run_findings(results: list) -> list[dict]:
    """Validation findings (Modules 2-4), rules only (no LLM calls), deterministic."""
    from app import validation

    return validation.run_validation(results)


# --- main --------------------------------------------------------------------------------------


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="test", choices=["dev", "test"])
    ap.add_argument("--no-llm", action="store_true", help="rules-only: never call the LLM")
    args = ap.parse_args()

    split_dir = ROOT / "data" / args.split
    packages = sorted(p for p in split_dir.iterdir() if p.is_dir()) if split_dir.exists() else []
    if not packages or not TRUTH_FILE.exists():
        raise SystemExit(f"No packages in data/{args.split}. Run `make data` first.")
    truth_all = json.loads(TRUTH_FILE.read_text())

    use_llm = (not args.no_llm) and pipeline.llm_enabled()
    why = "--no-llm" if args.no_llm else "no OPENAI_API_KEY"
    mode = "llm" if use_llm else f"rules_only ({why})"
    calls = {"n": 0}
    if use_llm:
        orig = llm.complete

        def counting(*a, **k):
            calls["n"] += 1
            return orig(*a, **k)

        llm.complete = counting

    cls, headers_p, headers_t, draw, insp, refs = [], [], [], [], [], []
    rows = {"pfmea": [0, 0, 0], "control_plan": [0, 0, 0], "process_flow": [0, 0, 0]}
    misses: list[str] = []
    findings_per_pkg: dict[str, list[dict]] = {}
    elapsed: list[float] = []
    for pkg_dir in packages:
        truth = truth_all[pkg_dir.name]
        t0 = time.perf_counter()
        results = {r.filename: r for r in pipeline.process_files(list(pkg_dir.iterdir()), use_llm)}
        elapsed.append(time.perf_counter() - t0)
        cls += score_classification(truth, results, misses)
        p, t = score_headers(truth, results, misses)
        headers_p += p
        headers_t += t
        draw += score_drawing(truth, results, misses)
        i_ok, i_ref = score_inspection(truth, results, misses)
        insp += i_ok
        refs += i_ref
        for k, (h, pn, tn) in score_rows(truth, results, misses).items():
            rows[k][0] += h
            rows[k][1] += pn
            rows[k][2] += tn
        findings_per_pkg[pkg_dir.name] = run_findings(list(results.values()))

    no_text = [ok for ok, is_nt in cls if is_nt]
    fields = sorted({k for row in headers_t for k in row})
    per_field = {}
    for f in fields:
        preds = [p for p in headers_p if f in p]
        trues = [t for t in headers_t if f in t]
        per_field[f] = field_accuracy(preds, trues, [f])[f]
    n_hdr = len(headers_t)
    header_acc = sum(p == t for p, t in zip(headers_p, headers_t, strict=True)) / n_hdr if n_hdr else 0.0

    def rate(h, t):
        return h / t if t else 0.0

    # Findings (Modules 2-4): match each planted defect to a finding by type AND key (characteristic,
    # document, failure mode, step), so a finding of the right type on the wrong item does not count.
    findings_summary, matched_ids = {}, set()
    for p in packages:
        truth = truth_all[p.name]
        for d in truth["defects"]:
            for k, f in enumerate(findings_per_pkg[p.name]):
                if _defect_matches(d, f, truth):
                    matched_ids.add((p.name, k))
    for dt in sorted({d["type"] for p in packages for d in truth_all[p.name]["defects"]}):
        planted = [(p.name, d) for p in packages for d in truth_all[p.name]["defects"] if d["type"] == dt]
        hit = sum(1 for n, d in planted
                  if any(_defect_matches(d, f, truth_all[n]) for f in findings_per_pkg[n]))  # fmt: skip
        n_pred = sum(1 for n in (p.name for p in packages) for f in findings_per_pkg[n] if _ftype(f) == dt)
        tp = sum(1 for n, k in matched_ids if _ftype(findings_per_pkg[n][k]) == dt)
        findings_summary[dt] = {"found": hit, "planted": len(planted), "recall": rate(hit, len(planted)),
                                "predicted": n_pred, "precision": rate(tp, n_pred)}  # fmt: skip
    unexpected, degraded = [], []
    for p in packages:
        truth = truth_all[p.name]
        scanned = {n for n, d in truth["documents"].items() if d["status"] == "no_text_extracted"}
        for k, f in enumerate(findings_per_pkg[p.name]):
            if (p.name, k) in matched_ids:
                continue
            if f["type"] == "document_not_machine_readable" and f["facts"].get("document") in scanned:
                continue  # expected: the scan is flagged for manual review
            if f["type"] == "comparison_not_possible":
                degraded.append((p.name, f))  # honest "manual review" instead of false findings
                continue
            unexpected.append((p.name, f))
    all_f = [(p.name, f) for p in packages for f in findings_per_pkg[p.name]]
    clean = [p.name for p in packages if not truth_all[p.name]["defects"]]
    fp_clean = [(n, f) for n, f in unexpected if n in clean]
    no_page_ok = ("missing_document", "document_not_machine_readable")  # nothing exists to cite a page from
    with_ev = [f for _, f in all_f if f["type"] in no_page_ok or any(
        e.get("document") and e.get("page") is not None for e in f["evidence"])]  # fmt: skip
    reports_ok = 0
    for p in packages:
        try:
            from app import report as report_mod
            from app.schemas import Finding

            fl = [Finding(**f) for f in findings_per_pkg[p.name]]
            pdf = report_mod.build_report(
                {"review_id": p.name}, [], fl, [], "Engineering review required", True)
            reports_ok += pdf.startswith(b"%PDF")
        except Exception as exc:  # noqa: BLE001
            misses.append(f"report generation failed for {p.name}: {exc}")
    pred_flags = [any(f["type"] != "document_not_machine_readable" for f in findings_per_pkg[p.name])
                  for p in packages]  # fmt: skip
    true_flags = [bool(truth_all[p.name]["defects"]) for p in packages]
    for n, f in unexpected:
        misses.append(f"unexpected finding in {n}: {f['type']} - {f['title']}")
    for p in packages:
        for d in truth_all[p.name]["defects"]:
            if not any(_defect_matches(d, f, truth_all[p.name]) for f in findings_per_pkg[p.name]):
                misses.append(f"planted defect not found in {p.name}: {d['type']} {json.dumps(d)[:120]}")

    results_json = {
        "data_source": "SYNTHETIC", "split": args.split, "mode": mode, "n_packages": len(packages),
        "n_documents": len(cls), "llm_calls": calls["n"],
        "module1": {
            "classification_accuracy": rate(sum(ok for ok, _ in cls), len(cls)),
            "no_text_detection_recall": rate(sum(no_text), len(no_text)),
            "header_field_accuracy": header_acc, "header_field_accuracy_by_field": per_field,
            "drawing_characteristic_accuracy": rate(sum(draw), len(draw)),
            "inspection_characteristic_accuracy": rate(sum(insp), len(insp)),
            "inspection_sample_ref_accuracy": rate(sum(refs), len(refs)),
            "rows": {k: {"recall": rate(v[0], v[2]), "precision": rate(v[0], v[1])} for k, v in rows.items()},
        },
        "findings": {
            "status": "built (rules + templates; LLM matching/explanations not measured without API key)",
            "by_defect_type": findings_summary,
            "unexpected_findings": len(unexpected),
            "comparisons_not_possible": len(degraded),
            "false_positive_findings_on_clean_packages": len(fp_clean),
            "package_level": precision_recall_f1(pred_flags, true_flags),
            "evidence_coverage": rate(len(with_ev), len(all_f)) if all_f else 1.0,
            "reports_generated": rate(reports_ok, len(packages)), "n_findings": len(all_f),
        },
        "seconds_per_package": sum(elapsed) / len(elapsed),
        "misses": misses,
    }
    RESULTS_FILE.write_text(json.dumps(results_json, indent=2))
    _print(results_json, args.split)


def _print(res: dict, split: str) -> None:
    m = res["module1"]
    print(f"Eval on data/{split} ({res['n_packages']} packages, {res['n_documents']} documents)"
          f"  [data_source: SYNTHETIC]  [mode: {res['mode']}]")  # fmt: skip
    print(f"\n{'Module 1 metric':<40}{'score':>8}{'target':>9}  ")
    for key in ("classification_accuracy", "no_text_detection_recall", "header_field_accuracy",
                "drawing_characteristic_accuracy", "inspection_characteristic_accuracy"):
        tgt = TARGETS[key]
        flag = "ok" if m[key] >= tgt else "BELOW"
        print(f"{key:<40}{m[key]:>8.2f}{tgt:>9.2f}  {flag}")  # fmt: skip
    print(f"{'inspection_sample_ref_accuracy':<40}{m['inspection_sample_ref_accuracy']:>8.2f}{'-':>9}")
    for k, v in m["header_field_accuracy_by_field"].items():
        print(f"  header {k:<33}{v:>8.2f}")
    for k, v in m["rows"].items():
        print(f"  rows {k:<35}{'recall ' + format(v['recall'], '.2f'):>16}  precision {v['precision']:.2f}")
    secs, tgt = res["seconds_per_package"], TARGETS["seconds_per_package"]
    print(f"{'seconds_per_package':<40}{secs:>8.2f}{tgt:>9.0f}  llm_calls={res['llm_calls']}")
    print(f"\nFindings (Modules 2-4): {res['findings']['status']}")
    for k, v in res["findings"]["by_defect_type"].items():
        print(f"  {k:<30} found {v['found']}/{v['planted']}  recall {v['recall']:.2f}"
              f"  precision {v['precision']:.2f}")
    f = res["findings"]
    print(f"  unexpected findings {f['unexpected_findings']}"
          f" (on clean packages {f['false_positive_findings_on_clean_packages']})"
          f"  comparisons not possible {f['comparisons_not_possible']}"
          f"  evidence coverage {f['evidence_coverage']:.2f}  reports generated {f['reports_generated']:.2f}")
    print(f"\n{len(res['misses'])} misses (first 25; full list in eval/results.json):")
    for line in res["misses"][:25]:
        print("  -", line)


if __name__ == "__main__":
    main()
