"""Evaluation metrics for S1-S12. Pure functions on plain data (no database, no app imports).

Every scoring function returns a dict: {value(s), target, passed, notes, method, ...}. `passed` is True/False,
or None when the criterion could not be computed.
"""

import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def field_accuracy(pred: list[dict], truth: list[dict], fields: list[str]) -> dict[str, float]:
    """Per-field exact-match accuracy over aligned lists of records."""
    if len(pred) != len(truth):
        raise ValueError("pred and truth must be the same length")
    if not pred:
        return {f: 0.0 for f in fields}
    pairs = list(zip(pred, truth, strict=True))
    return {f: sum(p.get(f) == t.get(f) for p, t in pairs) / len(pairs) for f in fields}


def precision_recall_f1(pred_flags: list[bool], true_flags: list[bool]) -> dict[str, float]:
    if len(pred_flags) != len(true_flags):
        raise ValueError("pred_flags and true_flags must be the same length")
    tp = sum(p and t for p, t in zip(pred_flags, true_flags, strict=True))
    fp = sum(p and not t for p, t in zip(pred_flags, true_flags, strict=True))
    fn = sum(not p and t for p, t in zip(pred_flags, true_flags, strict=True))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1, "tp": tp, "fp": fp, "fn": fn}


def per_type_breakdown(pred_flags: list[bool], true_types: list[str | None]) -> dict[str, dict[str, float]]:
    """Recall and counts per planted anomaly type (None = clean item)."""
    hit: dict[str, int] = defaultdict(int)
    total: dict[str, int] = defaultdict(int)
    for flagged, kind in zip(pred_flags, true_types, strict=True):
        if kind is None:
            continue
        total[kind] += 1
        hit[kind] += int(flagged)
    return {k: {"recall": hit[k] / total[k], "caught": hit[k], "total": total[k]} for k in total}


def result(value: Any, target: Any, passed: bool | None, notes: str, method: str, **extra: Any) -> dict:
    """Uniform shape of every S-criterion result."""
    return {"value": value, "target": target, "passed": passed, "notes": notes, "method": method, **extra}


def _ratio(num: int, den: int, empty: float = 1.0) -> float:
    return num / den if den else empty


def _comb2(n: int) -> int:
    return n * (n - 1) // 2


# ---------------------------------------------------------------- S1 duplicates


def duplicate_pairs(
    truth_group: dict[Any, str | None],
    pred_contact: dict[Any, Any],
    p_target: float = 0.98,
    r_target: float = 0.95,
) -> dict:
    """Pairwise precision/recall over raw records.

    truth_group: raw key -> auto_merge_group (empty/None = the record has no duplicate, own group).
    pred_contact: raw key -> final contact id (missing = its own contact).
    Only keys present in truth_group are scored. Pairs are counted from group sizes (no O(n^2) loop).
    """
    tg = {k: (g if g else ("__single__", k)) for k, g in truth_group.items()}
    pc = {k: pred_contact.get(k, ("__nocontact__", k)) for k in truth_group}
    cell = Counter((tg[k], pc[k]) for k in truth_group)
    tp = sum(_comb2(n) for n in cell.values())
    truth_pairs = sum(_comb2(n) for n in Counter(tg.values()).values())
    pred_pairs = sum(_comb2(n) for n in Counter(pc.values()).values())
    precision = _ratio(tp, pred_pairs)
    recall = _ratio(tp, truth_pairs)
    by_contact: dict[Any, set] = defaultdict(set)
    for k in truth_group:
        by_contact[pc[k]].add(tg[k])
    bad = [c for c, groups in by_contact.items() if len(groups) > 1]
    samples = [sorted(str(k) for k in truth_group if pc[k] == c)[:4] for c in bad[:5]]
    passed = precision >= p_target and recall >= r_target
    return result(
        {
            "precision": precision,
            "recall": recall,
            "tp_pairs": tp,
            "truth_pairs": truth_pairs,
            "pred_pairs": pred_pairs,
        },
        {"precision": p_target, "recall": r_target},
        passed,
        "Truth pair = two raw records in the same auto_merge_group; predicted pair = same final Contact.",
        "pairwise over raw records via contingency table",
        false_merge_samples=samples,
    )


def job_change_check(
    person_of: dict[Any, str],
    group_of: dict[Any, str | None],
    merge_class_of: dict[Any, str],
    pred_contact: dict[Any, Any],
    pending_pairs: set[frozenset],
) -> dict:
    """D4: job-change pairs (same person, different org) stay separate AND sit in merge_log as pending_review.

    Also counts D5 errors: raw records of different persons that ended up in one Contact.
    """
    by_person: dict[str, list] = defaultdict(list)
    for k, p in person_of.items():
        by_person[p].append(k)
    total = separate = pending = 0
    for keys in by_person.values():
        for a in keys:
            if merge_class_of.get(a) != "job_change":
                continue
            for b in keys:
                if b == a or group_of.get(a) == group_of.get(b):
                    continue
                total += 1
                ca, cb = pred_contact.get(a), pred_contact.get(b)
                if ca != cb:
                    separate += 1
                    if frozenset({ca, cb}) in pending_pairs:
                        pending += 1
    by_contact: dict[Any, set] = defaultdict(set)
    for k, c in pred_contact.items():
        if k in person_of:
            by_contact[c].add(person_of[k])
    wrong_person = sum(1 for persons in by_contact.values() if len(persons) > 1)
    passed = total > 0 and separate == total and pending == total and wrong_person == 0
    return result(
        {
            "job_change_pairs": total,
            "not_auto_merged": separate,
            "pending_review_rows": pending,
            "contacts_mixing_different_people": wrong_person,
        },
        "all job-change pairs separate + pending_review; no cross-person merges",
        passed,
        "D4 job-change pairs and D5 same-name-different-person records.",
        "set check over truth person ids",
    )


def d4_d5_check(
    truth_rows: list[dict],
    person_of: dict[Any, str],
    pred_contact: dict[Any, Any],
    pending_pairs: set[frozenset],
) -> dict:
    """Per-class identity labels from d4_d5_truth.csv (planted scenario, never engine output).

    D5 (same name, different person): both people exist, share no contact, and are not queued for review.
    D4 (job change, same person at two organisations): two or more contacts, linked by a pending_review pair.
    """
    contacts_of: dict[str, set] = defaultdict(set)
    for k, p in person_of.items():
        if k in pred_contact:
            contacts_of[p].add(pred_contact[k])
    d5 = [r for r in truth_rows if r["case"] == "D5"]
    d4 = [r for r in truth_rows if r["case"] == "D4"]
    d5_ok, d5_bad = 0, []
    for r in d5:
        a, b = contacts_of.get(r["true_person_id_a"], set()), contacts_of.get(r["true_person_id_b"], set())
        shared = a & b
        reviewed = any(frozenset({x, y}) in pending_pairs for x in a for y in b if x != y)
        if a and b and not shared and not reviewed:
            d5_ok += 1
        else:
            d5_bad.append({"pair": [r["true_person_id_a"], r["true_person_id_b"]], "shared": len(shared), "reviewed": reviewed})
    d4_ok, d4_bad = 0, []
    for r in d4:
        cs = sorted(contacts_of.get(r["true_person_id_a"], set()), key=str)
        linked = any(frozenset({x, y}) in pending_pairs for i, x in enumerate(cs) for y in cs[i + 1 :])
        if len(cs) >= 2 and linked:
            d4_ok += 1
        else:
            d4_bad.append({"person": r["true_person_id_a"], "contacts": len(cs), "pending_review_link": linked})
    return result(
        {
            "d5_cases": len(d5),
            "d5_separate_and_not_reviewed": d5_ok,
            "d4_cases": len(d4),
            "d4_separate_and_pending_review": d4_ok,
        },
        "every D5 pair separate with no review; every D4 person split in two contacts with a pending_review link",
        bool(d5 or d4) and d5_ok == len(d5) and d4_ok == len(d4),
        "Per-class counts from the planted labels in d4_d5_truth.csv.",
        "truth labels vs contacts and merge_log",
        failures=(d5_bad + d4_bad)[:5],
    )


# ---------------------------------------------------------------- S3 stages


def stage_accuracy(pred: dict[str, Any], truth: dict[str, str], target: float = 0.85) -> dict:
    """Exact stage accuracy. pred values: stage str or {"stage", "confidence"}; missing thread = wrong."""
    per: dict[str, dict] = {}
    confusion: dict[str, Counter] = defaultdict(Counter)
    errors = []
    correct = 0
    for tid, t_stage in sorted(truth.items()):
        p = pred.get(tid)
        p_stage = p.get("stage") if isinstance(p, dict) else p
        conf = p.get("confidence") if isinstance(p, dict) else None
        ok = p_stage == t_stage
        correct += ok
        row = per.setdefault(t_stage, {"n": 0, "correct": 0})
        row["n"] += 1
        row["correct"] += ok
        confusion[t_stage][p_stage or "<missing>"] += 1
        if not ok:
            errors.append({"thread_id": tid, "truth": t_stage, "pred": p_stage, "confidence": conf})
    for row in per.values():
        row["accuracy"] = row["correct"] / row["n"]
    worst = sorted(errors, key=lambda e: (-(e["confidence"] or 0.0), e["thread_id"]))[:10]
    acc = _ratio(correct, len(truth), 0.0)
    return result(
        acc,
        target,
        acc >= target,
        "Exact match of final deal stage vs stage_truth.csv.",
        "exact match per thread",
        n=len(truth),
        correct=correct,
        per_stage=per,
        confusion={k: dict(v) for k, v in confusion.items()},
        error_table=errors,
        worst_calls=worst,
    )


# ---------------------------------------------------------------- S4 ambiguity


def ambiguity_result(pred_flag: dict[str, bool], truth_flag: dict[str, bool], target: float = 0.80) -> dict:
    ids = sorted(set(truth_flag) | set(pred_flag))
    m = precision_recall_f1([bool(pred_flag.get(i)) for i in ids], [bool(truth_flag.get(i)) for i in ids])
    return result(
        {"recall": m["recall"], "precision": m["precision"]},
        {"recall": target, "precision": "reported"},
        m["recall"] >= target and sum(truth_flag.values()) > 0,
        "Flag = Deal.ambiguous. Precision is reported only.",
        "flagged threads vs planted ambiguous list",
        tp=m["tp"],
        fp=m["fp"],
        fn=m["fn"],
        n_planted=sum(1 for v in truth_flag.values() if v),
    )


# ---------------------------------------------------------------- S5 grounding

_QUOTE_TRANS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', " ": " "})


def _norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", s.translate(_QUOTE_TRANS)).strip()


def quote_in_body(quote: str, body: str) -> bool:
    """Verbatim check (whitespace and typographic quotes normalised, case sensitive)."""
    q = _norm_text(quote or "")
    return bool(q) and q in _norm_text(body or "")


_QUOTED_RE = re.compile(r"“([^”]{20,})”|\"([^\"]{20,})\"")


def draft_quotes(body: str) -> list[str]:
    """Quoted passages (>= 20 chars inside double quotes) a draft claims to take from the thread."""
    return [a or b for a, b in _QUOTED_RE.findall(body or "")]


def grounding_items_for_draft(draft_id: Any, body: str, cited_ids: list[str]) -> list[dict]:
    return [
        {"source": f"draft:{draft_id}", "message_ids": list(cited_ids), "quote": q}
        for q in draft_quotes(body)
    ]


def grounding_check(items: list[dict], bodies: dict[str, str]) -> dict:
    """items: {"source", "message_ids": [...], "quote"}. A quote passes if it is in ANY cited message body."""
    failures = []
    for it in items:
        ids = it.get("message_ids") or []
        known = [bodies[m] for m in ids if m in bodies]
        if not ids or len(known) != len(ids):
            failures.append({**it, "why": "cited message id missing or unknown"})
        elif not any(quote_in_body(it.get("quote", ""), b) for b in known):
            failures.append({**it, "why": "quote not verbatim in cited message"})
    n = len(items)
    value = _ratio(n - len(failures), n, 0.0)
    return result(
        value,
        1.0,
        n > 0 and not failures,
        "Every StageChange evidence quote and every quoted passage in a Draft body vs the cited EmailMessage "
        "body." + ("" if n else " No items found to check."),
        "verbatim substring after whitespace/quote normalisation",
        n_items=n,
        n_failures=len(failures),
        failure_samples=failures[:10],
    )


# ---------------------------------------------------------------- S6 routing

ROUTING_FIELDS = ("tier", "deal_type", "bucket", "sender")


def _s(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def routing_accuracy(pred: dict[str, dict], truth: dict[str, dict], target: float = 0.90) -> dict:
    per = {f: 0 for f in ROUTING_FIELDS}
    all_ok = 0
    errors = []
    for email, t in sorted(truth.items()):
        p = pred.get(email) or {}
        oks = {f: _s(p.get(f)) == _s(t.get(f)) for f in ROUTING_FIELDS}
        for f, ok in oks.items():
            per[f] += ok
        if all(oks.values()):
            all_ok += 1
        elif len(errors) < 10:
            errors.append(
                {
                    "email": email,
                    "wrong": [f for f, ok in oks.items() if not ok],
                    "pred": {f: p.get(f) for f in ROUTING_FIELDS},
                    "truth": {f: t.get(f) for f in ROUTING_FIELDS},
                }
            )
    n = len(truth)
    acc = _ratio(all_ok, n, 0.0)
    return result(
        acc,
        target,
        acc >= target,
        "Routing is rule-based, so S6 mainly proves the rules match the spec (inflation guard).",
        "per contact: tier, deal_type, bucket key and sender must ALL match",
        n=n,
        per_field={f: _ratio(c, n, 0.0) for f, c in per.items()},
        error_samples=errors,
    )


# ---------------------------------------------------------------- S7 bots


def bot_detection(
    pred: dict[str, bool],
    truth: dict[str, bool],
    truth_rule: dict[str, str] | None = None,
    p_target: float = 0.80,
    r_target: float = 0.85,
) -> dict:
    ids = sorted(set(truth) | {k for k, v in pred.items() if v})
    m = precision_recall_f1([bool(pred.get(i)) for i in ids], [bool(truth.get(i)) for i in ids])
    by_rule = {}
    if truth_rule:
        by_rule = per_type_breakdown(
            [bool(pred.get(i)) for i in ids],
            [truth_rule.get(i) or None if truth.get(i) else None for i in ids],
        )
    return result(
        {"recall": m["recall"], "precision": m["precision"], "f1": m["f1"]},
        {"recall": r_target, "precision": p_target},
        m["recall"] >= r_target and m["precision"] >= p_target,
        "Predicted = EngagementEvent.is_automated, joined to bot_truth by platform event id.",
        "event-level precision/recall",
        tp=m["tp"],
        fp=m["fp"],
        fn=m["fn"],
        by_rule=by_rule,
    )


# ---------------------------------------------------------------- S8 conference

IMAGE_FIELDS = ("name", "affiliation", "email", "research_topic")


def _loose(s: Any) -> str:
    return re.sub(r"[^a-z0-9@. ]+", "", _s(s).lower()).strip(" .")


def conference_score(
    extracted: dict[str, dict],
    truth_images: dict[str, dict],
    matched_email: dict[str, str | None],
    truth_match_emails: dict[str, set[str]],
    f_target: float = 0.90,
    m_target: float = 0.90,
) -> dict:
    """extracted: image -> fields; matched_email: image -> email_norm of matched Contact or None;
    truth_match_emails: image -> acceptable email_norms of the true person (empty = no existing contact)."""
    hit = {f: 0 for f in IMAGE_FIELDS}
    match_ok = 0
    for img, t in truth_images.items():
        e = extracted.get(img) or {}
        for f in IMAGE_FIELDS:
            hit[f] += _loose(e.get(f)) == _loose(t.get(f))
        want = truth_match_emails.get(img) or set()
        got = matched_email.get(img)
        match_ok += (got in want) if want else got is None
    n = len(truth_images)
    per_field = {f: _ratio(c, n, 0.0) for f, c in hit.items()}
    fa = _ratio(sum(hit.values()), n * len(IMAGE_FIELDS), 0.0)
    ma = _ratio(match_ok, n, 0.0)
    return result(
        {"field_accuracy": fa, "match_accuracy": ma},
        {"field_accuracy": f_target, "match_accuracy": m_target},
        fa >= f_target and ma >= m_target,
        "Vision LLM extraction vs conference_truth.json.",
        "case/punctuation-insensitive equality per field; match = right contact (or none)",
        n=n,
        per_field=per_field,
    )


# ---------------------------------------------------------------- S9 chatbot


def _kw_hits(text: str, keywords: list[str]) -> int:
    t = (text or "").lower()
    return sum(1 for k in keywords if k and k.lower() in t)


def chatbot_qa_score(replies: dict[str, dict], truth_rows: list[dict], target: float = 0.90) -> dict:
    """replies: question_id -> {"text", "sources" (passage ids), "in_scope"}.
    truth_rows: {"question_id", "in_scope" bool, "expected_passage_ids", "expected_keywords"} lists."""
    ins = [r for r in truth_rows if r["in_scope"]]
    outs = [r for r in truth_rows if not r["in_scope"]]
    ok_any = ok_all = 0
    wrong = []
    for r in ins:
        a = replies.get(r["question_id"]) or {}
        cites = bool(set(a.get("sources") or []) & set(r["expected_passage_ids"]))
        hits = _kw_hits(a.get("text", ""), r["expected_keywords"])
        good = bool(a.get("in_scope", True)) and cites and hits >= 1
        ok_any += good
        ok_all += bool(a.get("in_scope", True)) and cites and hits == len(r["expected_keywords"])
        if not good and len(wrong) < 10:
            wrong.append({"question_id": r["question_id"], "cites_expected": cites, "keyword_hits": hits})
    refused = sum(1 for r in outs if not (replies.get(r["question_id"]) or {}).get("in_scope", True))
    acc = _ratio(ok_any, len(ins), 0.0)
    ref = _ratio(refused, len(outs), 0.0)
    return result(
        {"correct": acc, "correct_all_keywords": _ratio(ok_all, len(ins), 0.0), "refusal": ref},
        {"correct": target, "refusal": 1.0},
        acc >= target and ref == 1.0 and bool(outs),
        "Correct = in scope, cites an expected passage id and contains >= 1 expected keyword.",
        "per-question checks, fresh session per question",
        n_in_scope=len(ins),
        n_out_of_scope=len(outs),
        wrong_samples=wrong,
    )


LEAD_FIELDS = ("name", "email", "organisation", "research_area", "interest")
_FREE_TEXT = {"research_area", "interest"}


def lead_field_match(field: str, got: Any, want: Any) -> bool:
    g, w = _loose(got), _loose(want)
    if not g or not w:
        return False
    if field in _FREE_TEXT:
        return g == w or w in g or g in w
    return g == w


def lead_fields_score(leads: dict[str, dict], truth: dict[str, dict], target: float = 0.95) -> dict:
    """leads: conversation id -> captured lead dict; truth: conversation id -> {"lead": {...}}."""
    hit = {f: 0 for f in LEAD_FIELDS}
    for cid, t in truth.items():
        got = leads.get(cid) or {}
        for f in LEAD_FIELDS:
            hit[f] += lead_field_match(f, got.get(f), (t.get("lead") or {}).get(f))
    n = len(truth)
    acc = _ratio(sum(hit.values()), n * len(LEAD_FIELDS), 0.0)
    return result(
        acc,
        target,
        acc >= target and n > 0,
        "Free-text fields (research_area, interest) match when one contains the other.",
        "field-level match over chatbot_conversations_truth.json",
        n_conversations=n,
        per_field={f: _ratio(c, n, 0.0) for f, c in hit.items()},
    )


# ---------------------------------------------------------------- S10 workflows


def workflow_compare(
    expected: dict[str, list[dict]],
    actual: dict[str, list[dict]],
    r_target: float = 0.95,
    p_target: float = 0.95,
) -> dict:
    """Action identity = (email_norm, type, key) within a workflow."""
    per = {}
    for wf in sorted(expected):
        exp = {(a["email_norm"], a["type"], a.get("key") or "") for a in expected[wf]}
        act = {(a["email_norm"], a["type"], a.get("key") or "") for a in actual.get(wf, [])}
        tp = len(exp & act)
        rec, prec = _ratio(tp, len(exp)), _ratio(tp, len(act))
        per[wf] = {
            "recall": rec,
            "precision": prec,
            "expected": len(exp),
            "actual": len(act),
            "matched": tp,
            "passed": rec >= r_target and prec >= p_target and bool(act or not exp),
            "missing_samples": [list(x) for x in sorted(exp - act)[:5]],
            "unexpected_samples": [list(x) for x in sorted(act - exp)[:5]],
        }
    passed = bool(per) and all(p["passed"] for p in per.values())
    return result(
        {wf: {"recall": p["recall"], "precision": p["precision"]} for wf, p in per.items()},
        {"recall": r_target, "precision": p_target},
        passed,
        "Each workflow passes on its own; set comparison of (email_norm, type, key).",
        "set comparison vs workflow_expected_actions.json",
        per_workflow=per,
    )


# ---------------------------------------------------------------- S11 dashboard


def flatten(d: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(d, dict):
        out: dict[str, Any] = {}
        for k, v in d.items():
            out.update(flatten(v, f"{prefix}.{k}" if prefix else str(k)))
        return out
    return {prefix: d}


def dashboard_compare(actual: dict, reference: dict) -> dict:
    """Exact comparison of every reference value (extra panels in `actual` are ignored)."""
    a, r = flatten(actual), flatten(reference)
    diffs = [
        {"path": k, "expected": v, "actual": a.get(k, "<missing>")} for k, v in r.items() if a.get(k) != v
    ]
    return result(
        _ratio(len(r) - len(diffs), len(r), 0.0),
        1.0,
        bool(r) and not diffs,
        "get_dashboard(db)['metrics'] vs truth/dashboard_reference.json, exact.",
        "exact leaf comparison",
        n_values=len(r),
        diffs=diffs[:20],
    )


def read_xlsx_rows(path: Path) -> list[dict]:
    """Rows of the hand-calculated reference: {"sheet", "text": [cells], "numbers": [numbers]}."""
    import openpyxl  # local import: only the harness needs it

    wb = openpyxl.load_workbook(path, data_only=True)
    rows = []
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            text = [str(c) for c in row if isinstance(c, str) and c.strip()]
            nums = [c for c in row if isinstance(c, (int, float)) and not isinstance(c, bool)]
            if text and nums:
                rows.append({"sheet": ws.title, "text": text, "numbers": nums})
    return rows


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def dashboard_vs_xlsx(actual: dict, rows: list[dict]) -> dict:
    """Best-effort: find, for each metric path, a row whose labels mention the leaf (and parent) names."""
    flat = flatten(actual)
    matched, mismatched, unfound = 0, [], []
    for path, val in flat.items():
        parts = [_slug(p) for p in path.split(".")]
        leaf, parent = parts[-1], (parts[-2] if len(parts) > 1 else None)
        cands = []
        for r in rows:
            labels = _slug(" ".join(r["text"] + [r["sheet"]]))
            if leaf in labels and (parent is None or parent in labels):
                cands.append(r)
        if not cands:
            unfound.append(path)
        elif any(val in r["numbers"] for r in cands):
            matched += 1
        else:
            mismatched.append({"path": path, "actual": val, "xlsx": [r["numbers"] for r in cands][:3]})
    n = len(flat)
    return result(
        _ratio(matched, n, 0.0),
        1.0,
        n > 0 and matched == n,
        "Hand-calculated xlsx reference; rows located by label text (best effort, layout is G1's).",
        "label-matched numeric comparison",
        n_values=n,
        matched=matched,
        mismatched=mismatched[:20],
        not_found_in_xlsx=unfound[:20],
    )


# ---------------------------------------------------------------- S12 speed and cost


def speed_cost(
    phases: dict[str, float],
    llm_rows: list[dict],
    n_threads: int,
    n_drafts: int,
    limit_s: float = 180.0,
    scoring_phases: dict[str, float] | None = None,
) -> dict:
    """llm_rows: {"purpose", "mode", "cost_usd", "tokens_in", "tokens_out"}.

    Definition (one sentence): S12 = wall clock of the pipeline a user triggers (run_cycle + W1-W5 + approve_all
    + violation replay) must be <= limit_s. Time spent inside the scoring step on LLM calls the pipeline does not
    make (S8 re-extraction, S9 chat Q&A) is reported separately as `scoring_phases`, and the verdict also states
    whether the limit still holds with those included."""
    total = sum(phases.values())
    scoring = dict(scoring_phases or {})
    with_scoring = total + sum(scoring.values())
    by_purpose: dict[str, dict] = {}
    for r in llm_rows:
        b = by_purpose.setdefault(r["purpose"], {"calls": 0, "cost_usd": 0.0})
        b["calls"] += 1
        b["cost_usd"] += r.get("cost_usd") or 0.0
    cost = sum(b["cost_usd"] for b in by_purpose.values())
    stage = sum(b["cost_usd"] for p, b in by_purpose.items() if "stage" in p)
    draft = sum(b["cost_usd"] for p, b in by_purpose.items() if "draft" in p)
    return result(
        {
            "total_seconds": total,
            "cycle_only_seconds": phases.get("run_cycle"),
            "with_scoring_calls_seconds": round(with_scoring, 3),
            "within_limit_including_scoring_calls": with_scoring <= limit_s,
            "llm_cost_total_usd": cost,
            "llm_cost_per_thread_usd": _ratio(stage, n_threads, 0.0),
            "llm_cost_per_draft_usd": _ratio(draft, n_drafts, 0.0),
        },
        {"total_seconds": limit_s},
        total <= limit_s,
        "Pipeline wall clock (cycle + W1-W5 + approve_all + violation replay) vs the limit. "
        "`with_scoring_calls_seconds` adds the S8/S9 scoring LLM calls. One run only: repeat before relying "
        "on the margin. Offline mode costs 0 by definition.",
        "time.perf_counter per phase; LlmCall rows",
        scoring_phases=scoring,
        phases=phases,
        llm_calls=len(llm_rows),
        llm_by_purpose=by_purpose,
        n_threads=n_threads,
        n_drafts=n_drafts,
    )
