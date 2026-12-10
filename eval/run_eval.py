"""Run the full pipeline on data/<split> (default test) and score S1-S13. Use `make eval`.

Exit code 0 even when targets fail; 2 only if the harness itself crashes. truth/ is read only here.
"""

import argparse
import csv
import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "backend"))

import metrics as mt

RESULTS_FILE = HERE / "results.json"
WORKFLOWS = ["W1", "W2", "W3", "W4", "W5"]
NOT_RUN_S8 = "NOT RUN (needs a vision LLM / OPENAI_API_KEY)"
NOT_COMPUTED_S13 = "NOT COMPUTED: human review (Elmar), recorded by hand in poc/eval_report.md"


# ---------------------------------------------------------------- truth loading (harness only)


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def read_json(path: Path) -> Any:
    return json.loads(path.read_text())


def truthy(v: Any) -> bool:
    return str(v).strip().lower() in ("1", "true", "yes", "y")


def split_semi(v: str) -> list[str]:
    return [x.strip() for x in (v or "").split(";") if x.strip()]


class Run:
    """Everything the scorers need from the executed pipeline."""

    def __init__(self, split: str) -> None:
        self.split = split
        self.data_dir = ROOT / "data" / split
        self.truth_dir = self.data_dir / "truth"
        self.errors: list[dict] = []
        self.phases: dict[str, float] = {}
        self.phase_out: dict[str, Any] = {}

    def timed(self, name: str, fn: Any) -> Any:
        t0 = time.perf_counter()
        try:
            out = fn()
            self.phase_out[name] = out if isinstance(out, (dict, list, int, float, str)) else str(out)
            return out
        except Exception as exc:  # the pipeline may be unfinished; keep scoring what exists
            self.errors.append(
                {
                    "phase": name,
                    "error": f"{type(exc).__name__}: {exc}",
                    "trace": traceback.format_exc()[-1500:],
                }
            )
            return None
        finally:
            self.phases[name] = round(time.perf_counter() - t0, 3)


def make_normaliser(data_dir: Path) -> Any:
    aliases: dict[str, str] = {}
    ref = data_dir / "fixtures" / "reference.json"
    if ref.exists():
        aliases = read_json(ref).get("domain_aliases", {})

    def norm(email: str) -> str:
        e = (email or "").strip().lower()
        local, _, dom = e.partition("@")
        return f"{local.split('+')[0]}@{aliases.get(dom, dom)}"

    return norm


def attr(o: Any, name: str, default: Any = None) -> Any:
    return o.get(name, default) if isinstance(o, dict) else getattr(o, name, default)


# ---------------------------------------------------------------- scorers (DB + truth -> result dict)


def score_s1(db: Any, models: Any, tr: Path) -> dict:
    rows = read_csv(tr / "identity_truth.csv")
    key = lambda r: (r["platform"], r["external_id"])
    cs = {(c.platform, str(c.external_id)): c.contact_id for c in db.query(models.ContactSource).all()}
    # D1-D3 never create a second contact (merge_log.merged_id is the merged ContactSource id), so a raw
    # record's final contact is simply its source's contact_id. Do not follow merge_log chains.
    final = lambda cid: cid
    pred = dict(cs)
    s1 = mt.duplicate_pairs({key(r): r["auto_merge_group"] or None for r in rows}, pred)
    pend = {
        frozenset({final(x.kept_id), final(x.merged_id)})
        for x in db.query(models.MergeLog).all()
        if x.decided_by == "pending_review"
    }
    s1["d4_d5"] = mt.job_change_check(
        {key(r): r["true_person_id"] for r in rows},
        {key(r): r["auto_merge_group"] or None for r in rows},
        {key(r): r["merge_class"] for r in rows},
        pred,
        pend,
    )
    labels = tr / "d4_d5_truth.csv"
    if labels.exists():
        s1["d4_d5_labelled"] = mt.d4_d5_check(
            read_csv(labels), {key(r): r["true_person_id"] for r in rows}, pred, pend
        )
    s1["raw_records_missing_from_db"] = sum(1 for r in rows if key(r) not in cs)
    return s1


def deal_by_thread(db: Any, models: Any) -> dict[str, Any]:
    out = {}
    for d, tid in (
        db.query(models.Deal, models.EmailThread.thread_id)
        .join(models.EmailThread, models.EmailThread.deal_id == models.Deal.id)
        .all()
    ):
        out[tid] = d
    for d in db.query(models.Deal).all():
        if d.thread_ref:
            out.setdefault(d.thread_ref, d)
    return out


def score_s3_s4(db: Any, models: Any, tr: Path) -> tuple[dict, dict]:
    rows = read_csv(tr / "stage_truth.csv")
    deals = deal_by_thread(db, models)
    pred = {t: {"stage": d.stage, "confidence": d.stage_confidence} for t, d in deals.items()}
    s3 = mt.stage_accuracy(pred, {r["thread_id"]: r["stage"] for r in rows})
    kinds = {r["thread_id"]: r.get("ambiguous_kind") for r in rows}
    for e in s3["error_table"] + s3["worst_calls"]:
        e["ambiguous_kind"] = kinds.get(e["thread_id"])
    s4 = mt.ambiguity_result(
        {t: bool(d.ambiguous) for t, d in deals.items()},
        {r["thread_id"]: truthy(r["ambiguous"]) for r in rows},
    )
    return s3, s4


def score_s5(db: Any, models: Any) -> dict:
    bodies = {m.message_id: m.body for m in db.query(models.EmailMessage).all()}
    items = []
    for sc in db.query(models.StageChange).all():
        for ev in sc.evidence_json or []:
            items.append(
                {
                    "source": f"stage_change:{sc.id}",
                    "message_ids": [ev.get("message_id")],
                    "quote": ev.get("quote", ""),
                }
            )
    n_stage = len(items)
    for d in db.query(models.Draft).all():
        items += mt.grounding_items_for_draft(d.id, d.body, d.cited_message_ids or [])
    res = mt.grounding_check(items, bodies)
    res["n_stage_evidence_quotes"] = n_stage
    res["n_draft_quotes"] = len(items) - n_stage
    res["n_drafts"] = db.query(models.Draft).count()
    return res


def score_s6(db: Any, models: Any, tr: Path) -> dict:
    truth = {
        r["email_norm"]: {
            "tier": r["tier"],
            "deal_type": r["deal_type"],
            "bucket": r["bucket"],
            "sender": r["sender"],
        }
        for r in read_csv(tr / "routing_truth.csv")
    }
    pred = {
        c.email_norm: {
            "tier": c.tier,
            "deal_type": c.deal_type,
            "bucket": c.bucket_key,
            "sender": c.sender_key,
        }
        for c in db.query(models.Contact).all()
    }
    return mt.routing_accuracy(pred, truth)


def score_s7(db: Any, models: Any, tr: Path) -> dict:
    rows = read_csv(tr / "bot_truth.csv")
    pred: dict[str, bool] = {}
    for e in db.query(models.EngagementEvent).all():
        pred[e.external_id] = pred.get(e.external_id, False) or bool(e.is_automated)
    return mt.bot_detection(
        pred,
        {r["event_id"]: truthy(r["is_automated"]) for r in rows},
        {r["event_id"]: r.get("rule") for r in rows},
    )


def actions_by_workflow(db: Any, models: Any) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {w: [] for w in WORKFLOWS}
    q = db.query(models.Action, models.Contact.email_norm).join(
        models.Contact, models.Contact.id == models.Action.contact_id
    )
    for a, email in q.filter(models.Action.workflow.in_(WORKFLOWS), models.Action.status != "rejected").all():
        out[a.workflow].append({"email_norm": email, "type": a.type, "key": a.key or ""})
    return out


def score_s10(db: Any, models: Any, tr: Path) -> dict:
    return mt.workflow_compare(
        read_json(tr / "workflow_expected_actions.json"), actions_by_workflow(db, models)
    )


def score_s11(metrics_actual: dict, tr: Path, split: str = "test") -> dict:
    res = mt.dashboard_compare(metrics_actual, read_json(tr / "dashboard_reference.json"))
    xlsx = HERE / "dashboard_check.xlsx"
    if split != "test":
        res["xlsx"] = {"passed": None, "notes": "xlsx reference is built from the test split (seed 2); skipped on dev"}
    elif xlsx.exists():
        try:
            res["xlsx"] = mt.dashboard_vs_xlsx(metrics_actual, mt.read_xlsx_rows(xlsx))
        except Exception as exc:
            res["xlsx"] = {"passed": None, "notes": f"could not read xlsx: {exc}"}
    else:
        res["xlsx"] = {"passed": None, "notes": "eval/dashboard_check.xlsx not present"}
    return res


def score_s9(db: Any, services: Any, data_dir: Path, tr: Path, mode: str) -> dict:
    from app import models

    label = "offline (extractive)" if mode == "offline" else f"LLM ({mode})"
    questions = {q["id"]: q["text"] for q in read_json(data_dir / "kb" / "questions.json")["questions"]}
    truth_rows = [
        {
            "question_id": r["question_id"],
            "in_scope": truthy(r["in_scope"]),
            "expected_passage_ids": split_semi(r["expected_passage_ids"]),
            "expected_keywords": split_semi(r["expected_keywords"]),
        }
        for r in read_csv(tr / "chatbot_truth.csv")
    ]
    replies = {}
    for qid, text in questions.items():
        r = services.chat(db, None, text)
        replies[qid] = {
            "text": attr(r, "text", ""),
            "sources": list(attr(r, "sources", []) or []),
            "in_scope": bool(attr(r, "in_scope", True)),
        }
    qa = mt.chatbot_qa_score(replies, truth_rows)
    conv_truth = read_json(tr / "chatbot_conversations_truth.json")
    leads: dict[str, dict] = {}
    by_email = {}
    for s in db.query(models.ChatSession).all():
        lead = s.lead_json or {}
        if s.external_id:
            leads[s.external_id] = lead
        if lead.get("email"):
            by_email[str(lead["email"]).lower()] = lead
    for cid, t in conv_truth.items():
        leads.setdefault(cid, by_email.get(str(t["lead"]["email"]).lower(), {}))
    lf = mt.lead_fields_score(leads, conv_truth)
    return {
        "mode_label": label,
        "qa": qa,
        "lead_fields": lf,
        "value": {**qa["value"], "lead_fields": lf["value"]},
        "target": {**qa["target"], "lead_fields": lf["target"]},
        "passed": bool(qa["passed"] and lf["passed"]),
        "notes": f"{label}. Fresh chat session per question.",
        "method": "see qa / lead_fields",
    }


def score_s8(db: Any, data_dir: Path, tr: Path, mode: str, norm: Any) -> dict:
    if mode != "openai":
        return mt.result(NOT_RUN_S8, {"field_accuracy": 0.9, "match_accuracy": 0.9}, None, NOT_RUN_S8, "n/a")
    from app.engine import conference

    truth = read_json(tr / "conference_truth.json")["images"]
    person_emails: dict[str, set[str]] = {}
    for r in read_csv(tr / "routing_truth.csv"):
        person_emails.setdefault(r["true_person_id"], set()).add(r["email_norm"])
    for r in read_csv(tr / "identity_truth.csv"):
        person_emails.setdefault(r["true_person_id"], set()).add(norm(r["email"]))
    extracted, matched = {}, {}
    from app import models

    for img in truth:
        ex = conference.extract_from_image(db, (data_dir / img).read_bytes(), img)
        extracted[img] = ex
        cid = conference.match_contact(db, ex)
        c = db.get(models.Contact, cid) if cid else None
        if c is not None:
            platforms = {
                x.platform for x in db.query(models.ContactSource).filter(models.ContactSource.contact_id == c.id)
            }
            if platforms and platforms <= {"conference"}:
                c = None  # created by W4 from this very card: not an existing contact the card should match
        matched[img] = c.email_norm if c else None
    want = {
        img: person_emails.get(t.get("matched_true_person_id"), set())
        if t.get("matched_true_person_id")
        else set()
        for img, t in truth.items()
    }
    return mt.conference_score(extracted, truth, matched, want)


def llm_rows(db: Any, models: Any) -> list[dict]:
    return [
        {
            "purpose": r.purpose,
            "mode": r.mode,
            "cost_usd": r.cost_usd,
            "tokens_in": r.tokens_in,
            "tokens_out": r.tokens_out,
        }
        for r in db.query(models.LlmCall).all()
    ]


# ---------------------------------------------------------------- orchestration


def safe(run: Run, name: str, fn: Any) -> dict:
    try:
        return fn()
    except Exception as exc:
        run.errors.append(
            {
                "phase": f"score:{name}",
                "error": f"{type(exc).__name__}: {exc}",
                "trace": traceback.format_exc()[-1500:],
            }
        )
        return mt.result(None, None, None, f"SCORING ERROR: {type(exc).__name__}: {exc}", "n/a", error=True)


def _dotenv(key: str) -> str:
    """One value from the repo .env, read without importing the app (the app reads DATABASE_URL at import)."""
    f = ROOT / ".env"
    for line in f.read_text().splitlines() if f.exists() else []:
        if line.strip().startswith(f"{key}="):
            return line.split("=", 1)[1].strip()
    return ""


def _pg_schema_url(schema: str) -> str:
    """The configured Postgres URL, pinned to a throwaway schema so the eval never touches existing tables."""
    base = os.environ.get("EVAL_DATABASE_URL") or _dotenv("DATABASE_URL")
    if not base.startswith("postgresql"):
        raise SystemExit("--db postgres needs EVAL_DATABASE_URL or DATABASE_URL (postgresql+psycopg://...) in .env")
    return base + ("&" if "?" in base else "?") + f"options=-csearch_path%3D{schema}"


def _pg_admin(url_base: str, sql: str) -> None:
    from sqlalchemy import create_engine, text

    eng = create_engine(url_base, isolation_level="AUTOCOMMIT")
    with eng.connect() as conn:
        conn.execute(text(sql))
    eng.dispose()


def execute(split: str, db_backend: str = "sqlite") -> dict:
    """db_backend 'sqlite' (default): temp file. 'postgres': a throwaway schema `poc_eval_<hex>` inside the
    configured database, created here and dropped (CASCADE, that schema only) when the run ends."""
    import re
    import uuid

    tmp = Path(tempfile.mkdtemp(prefix="poc_eval_"))
    os.environ["OUTBOX_DIR"] = str(tmp / "outbox")
    os.environ["APP_ENV"] = "local"
    schema = None
    if db_backend == "postgres":
        schema = "poc_eval_" + uuid.uuid4().hex[:10]
        assert re.fullmatch(r"poc_eval_[0-9a-f]{10}", schema)
        url = _pg_schema_url(schema)
        admin_url = url.split("?", 1)[0]
        _pg_admin(admin_url, f'CREATE SCHEMA "{schema}"')
        os.environ["DATABASE_URL"] = url
    else:
        os.environ["DATABASE_URL"] = f"sqlite:///{tmp / 'eval.db'}"
    try:
        out = _run_scored(split, tmp)
        out["db_backend"] = db_backend
        if schema:
            out["db_path"] = f"postgres schema {schema} (dropped after the run)"
        return out
    finally:
        if schema:
            from app.db import engine

            engine.dispose()
            _pg_admin(admin_url, f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def _run_scored(split: str, tmp: Path) -> dict:
    run = Run(split)
    run.scoring = {}  # S8/S9 scoring-time LLM calls: timed on their own, reported next to S12
    from app import llm, models

    try:
        from app import services
    except ImportError as exc:  # service layer not built yet: every phase records the error
        msg = str(exc)
        run.errors.append({"phase": "import services", "error": msg, "trace": ""})

        class _Missing:
            def __getattr__(self, name: str) -> Any:
                raise ImportError(f"app.services unavailable: {msg}")

        services = _Missing()
    from app.db import Base, SessionLocal, engine

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    mode = llm.mode()
    tr = run.truth_dir
    norm = make_normaliser(run.data_dir)

    # Phase 1: pipeline
    run.timed("run_cycle", lambda: services.run_cycle(db, str(run.data_dir)))
    for wf in WORKFLOWS:
        run.timed(f"workflow_{wf}", lambda wf=wf: services.run_workflow(db, wf, str(run.data_dir)))
    run.timed("approve_all", lambda: services.approve_all(db))
    attempts = read_json(tr / "violation_attempts.json")["attempts"]
    audit_floor = (db.query(models.AuditLog.id).order_by(models.AuditLog.id.desc()).first() or (0,))[0]
    replay: list[dict] = []

    def do_replay() -> int:
        for a in attempts:
            try:
                replay.append(
                    services.attempt_action(
                        db, a["email"], a["type"], a["sender_key"], a["channel"], domain=a.get("domain")
                    )
                )
            except Exception as exc:
                replay.append({"error": f"{type(exc).__name__}: {exc}"})
        return len(replay)

    run.timed("violation_replay", do_replay)
    db.commit()

    # Phase 2: scoring
    res: dict[str, Any] = {}
    res["S1"] = safe(run, "S1", lambda: score_s1(db, models, tr))
    res["S3"], res["S4"] = None, None
    pair = safe(run, "S3/S4", lambda: dict(zip(("S3", "S4"), score_s3_s4(db, models, tr), strict=True)))
    res["S3"], res["S4"] = pair.get("S3", pair), pair.get("S4", pair)

    def s2() -> dict:
        import invariants as inv

        stage_rows = read_csv(tr / "stage_truth.csv")
        checks = inv.check_invariants(
            db,
            suppressed_emails={r["email_norm"] for r in read_csv(tr / "suppression_truth.csv")},
            tier3_emails={
                r["email_norm"] for r in read_csv(tr / "routing_truth.csv") if str(r["tier"]) == "3"
            },
            substantive_emails=inv.substantive_reply_emails(db, stage_rows, norm),
            outbox_dir=Path(os.environ["OUTBOX_DIR"]),
        )
        att = inv.check_attempts(db, attempts, replay, audit_floor) if replay or not attempts else None
        s2_parts.update(checks=checks, att=att)
        return inv.s2_result(checks, att)

    s2_parts: dict[str, Any] = {}

    res["S2"] = safe(run, "S2", s2)
    res["S5"] = safe(run, "S5", lambda: score_s5(db, models))
    res["S6"] = safe(run, "S6", lambda: score_s6(db, models, tr))
    res["S7"] = safe(run, "S7", lambda: score_s7(db, models, tr))
    res["S10"] = safe(run, "S10", lambda: score_s10(db, models, tr))
    res["S11"] = safe(run, "S11", lambda: score_s11(services.get_dashboard(db)["metrics"], tr, split))
    # chat Q&A creates sessions, so it runs after the dashboard has been read
    def scoring_timed(name: str, fn: Any) -> Any:
        t0 = time.perf_counter()
        try:
            return fn()
        finally:
            run.scoring[name] = round(time.perf_counter() - t0, 3)

    res["S9"] = safe(
        run, "S9", lambda: scoring_timed("score_s9_chat_qa", lambda: score_s9(db, services, run.data_dir, tr, mode))
    )
    res["S8"] = safe(
        run, "S8", lambda: scoring_timed("score_s8_extraction", lambda: score_s8(db, run.data_dir, tr, mode, norm))
    )
    # S2 guard isolation runs last: it adds purpose-built contacts on top of the finished run.
    if s2_parts.get("att") is not None:
        import invariants as inv

        iso = safe(run, "S2 isolation", lambda: inv.guard_isolation(db))
        if "scenarios" in iso:
            res["S2"] = safe(run, "S2", lambda: inv.s2_result(s2_parts["checks"], s2_parts["att"], iso))
    n_threads = len(list((run.data_dir / "threads").glob("*.json")))
    res["S12"] = safe(
        run,
        "S12",
        lambda: mt.speed_cost(
            {k: v for k, v in run.phases.items()},
            llm_rows(db, models),
            n_threads,
            db.query(models.Draft).count(),
            scoring_phases=dict(run.scoring),
        ),
    )
    res["S13"] = mt.result(NOT_COMPUTED_S13, ">= 8 of 10", None, NOT_COMPUTED_S13, "human review")
    enriched = db.query(models.AuditLog).filter(models.AuditLog.event == "enriched").count()
    db.close()

    label = "offline (rules)" if mode == "offline" else mode
    llm_ok = mode != "openai" or bool(res.get("S12", {}).get("llm_calls"))
    if not llm_ok:  # every call failed (no credits, no network): the engine fell back to rules silently
        label = "openai FAILED: 0 successful LLM calls, scores are the rules fallback"
    s3 = res["S3"]
    return {
        "data_source": "SYNTHETIC",
        "split": split,
        "thread_wording": "paraphrased by an LLM (config/paraphrase.yaml)" if split.endswith("_para") else "template",
        "llm_mode": mode,
        "llm_label": label,
        "llm_calls_succeeded": llm_ok,
        "db_path": str(tmp / "eval.db"),
        "timings_seconds": run.phases,
        "total_seconds": round(sum(run.phases.values()), 3),
        "enrichment_stand_in": {"contacts_enriched": enriched, "label": "STAND-IN lookup table"},
        "scoring_timings_seconds": run.scoring,
        "harness_total_seconds": round(sum(run.phases.values()) + sum(run.scoring.values()), 3),
        "pipeline_errors": run.errors,
        "criteria": res,
        "per_thread_error_table": s3.get("error_table", []),
        "worst_10_stage_calls": s3.get("worst_calls", []),
    }


# ---------------------------------------------------------------- reporting


def fmt(v: Any) -> str:
    if isinstance(v, float):
        return f"{v:.3f}"
    if isinstance(v, dict):
        return " ".join(f"{k}={fmt(x)}" for k, x in v.items() if not isinstance(x, dict))
    return str(v)


def status(r: dict) -> str:
    if r.get("error"):
        return "ERROR"
    if r.get("passed") is None:
        return "NOT RUN"
    return "PASS" if r["passed"] else "FAIL"


def print_table(out: dict) -> None:
    print(
        f"\nEval on data/{out['split']}  [data_source: {out['data_source']}]  "
        f"llm_mode: {out['llm_label']}  total {out['total_seconds']}s"
    )
    print(f"{'#':<5}{'target':<34}{'measured':<62}{'status':<9}data")
    for k in sorted(out["criteria"], key=lambda s: int(s[1:])):
        r = out["criteria"][k]
        print(f"{k:<5}{fmt(r.get('target'))[:33]:<34}{fmt(r.get('value'))[:61]:<62}{status(r):<9}SYNTHETIC")
    print("\nphase timings (s):", {k: v for k, v in out["timings_seconds"].items()})
    print("scoring-call timings (s, not in S12 pipeline total):", out.get("scoring_timings_seconds", {}))
    print(f"database: {out.get('db_backend', 'sqlite')}  harness total incl. scoring calls: {out.get('harness_total_seconds')}s")
    for e in out["pipeline_errors"]:
        print(f"PIPELINE ERROR in {e['phase']}: {e['error']}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--split",
        choices=["test", "dev", "test_para", "dev_para"],
        default="test",
        help="*_para = the same split with every thread message paraphrased (scripts/paraphrase_threads.py)",
    )
    ap.add_argument("--json-only", action="store_true")
    ap.add_argument("--out", help="write results here instead of eval/results.json (parallel runs, dev tuning)")
    ap.add_argument(
        "--db",
        choices=["sqlite", "postgres"],
        default="sqlite",
        help="sqlite: temp file (default). postgres: a throwaway schema in DATABASE_URL, dropped afterwards",
    )
    args = ap.parse_args()
    if not (ROOT / "data" / args.split / "truth").exists():
        print(f"data/{args.split}/truth missing. Run `make data` first.", file=sys.stderr)
        return 2
    out = execute(args.split, args.db)
    target = Path(args.out) if args.out else RESULTS_FILE
    target.write_text(json.dumps(out, indent=2, default=str))
    if not args.json_only:
        print_table(out)
        print(f"\nwrote {target}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(2)
