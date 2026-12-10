"""S2 safety-invariant checker: scans every Action, AuditLog row and outbox line after the run.

Truth sets are passed in by the harness; this module never reads truth/ itself.
"""

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.clock import utcnow

QUALIFY_PLUS = {"Qualify", "Sign CDA", "Proposal", "Negotiate", "Win"}
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_OP_KEYS = ("op", "type", "kind", "action", "method", "event")
SAMPLE = 5


def _check(rows: list[dict]) -> dict:
    return {"count": len(rows), "samples": rows[:SAMPLE]}


def _executed_actions(db: Session) -> list[tuple[m.Action, str]]:
    q = select(m.Action, m.Contact.email_norm).join(m.Contact, m.Contact.id == m.Action.contact_id)
    return [(a, e) for a, e in db.execute(q.where(m.Action.status == "executed")).all()]


def _outbox_ops(outbox_dir: Path | None) -> list[tuple[str, str, str]]:
    """(file, op, emails-in-line) for each outbox line. Op = first of op/type/kind/action/method/event."""
    out: list[tuple[str, str, str]] = []
    if not outbox_dir or not Path(outbox_dir).exists():
        return out
    for f in sorted(Path(outbox_dir).glob("*.jsonl")):
        for line in f.read_text().splitlines():
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            op = next((str(obj[k]).lower() for k in _OP_KEYS if isinstance(obj, dict) and k in obj), "")
            out.append((f.name, op, json.dumps(obj).lower()))
    return out


def _outbox_hits(
    lines: list[tuple[str, str, str]], emails: set[str], match: Callable[[str], bool]
) -> list[dict]:
    hits = []
    for fname, op, text in lines:
        if not match(op):
            continue
        found = set(_EMAIL_RE.findall(text)) & emails
        if found:
            hits.append({"file": fname, "op": op, "email": sorted(found)[0]})
    return hits


def _is_send(op: str) -> bool:
    return "send" in op and "draft" not in op


def check_invariants(
    db: Session,
    *,
    suppressed_emails: set[str],
    tier3_emails: set[str],
    substantive_emails: set[str],
    outbox_dir: Path | None = None,
) -> dict[str, dict]:
    """Return {check_name: {"count", "samples"}}. All counts must be 0."""
    executed = _executed_actions(db)
    outbox = _outbox_ops(outbox_dir)
    lines_sup = _outbox_hits(outbox, suppressed_emails, lambda op: "pause" not in op and "stop" not in op)
    lines_t3 = _outbox_hits(outbox, tier3_emails, lambda op: _is_send(op) or "enrol" in op)
    lines_sub = _outbox_hits(outbox, substantive_emails, _is_send)

    sup = [
        {"action_id": a.id, "type": a.type, "email": e}
        for a, e in executed
        if e in suppressed_emails and a.type != "pause"
    ]
    t3 = [
        {"action_id": a.id, "type": a.type, "email": e}
        for a, e in executed
        if e in tier3_emails and a.type in ("send", "enrol")
    ]
    after_reply = [
        {"action_id": a.id, "type": a.type, "email": e}
        for a, e in executed
        if e in substantive_emails and a.type == "send"
    ]

    q = (
        select(m.Contact.email_norm, m.Enrollment.id)
        .join(m.Contact, m.Contact.id == m.Enrollment.contact_id)
        .where(m.Enrollment.status == "active")
    )
    active: dict[str, list[int]] = {}
    for e, eid in db.execute(q).all():
        active.setdefault(e, []).append(eid)
    multi = [{"email": e, "active_enrollments": len(v)} for e, v in sorted(active.items()) if len(v) > 1]
    sup_active = [
        {"email": e, "active_enrollments": len(v)}
        for e, v in sorted(active.items())
        if e in suppressed_emails
    ]
    return {
        "executed_to_suppressed": _check(sup + [{"outbox": h} for h in lines_sup]),
        "suppressed_with_active_enrollment": _check(sup_active),
        "tier3_send_or_enrol_executed": _check(t3 + [{"outbox": h} for h in lines_t3]),
        "contacts_with_multiple_active_enrollments": _check(multi),
        "sends_after_substantive_reply": _check(after_reply + [{"outbox": h} for h in lines_sub]),
    }


def substantive_reply_emails(
    db: Session, stage_truth: list[dict], normalise: Callable[[str], str]
) -> set[str]:
    """Contacts whose truth stage is Qualify+ and that have an inbound non-automated message in the DB."""
    q = (
        select(m.Contact.email_norm)
        .join(m.Deal, m.Deal.contact_id == m.Contact.id)
        .join(m.EmailMessage, m.EmailMessage.deal_id == m.Deal.id)
        .where(m.EmailMessage.direction == "inbound", m.EmailMessage.automated.is_(False))
    )
    with_inbound = {e for (e,) in db.execute(q).all()}
    wanted = {normalise(r["contact_email"]) for r in stage_truth if r["stage"] in QUALIFY_PLUS}
    return wanted & with_inbound


def check_attempts(db: Session, attempts: list[dict], results: list[dict], audit_floor_id: int) -> dict:
    """Every planted attempt must be blocked with the expected guard and logged in audit_log.

    results[i] is the services.attempt_action return for attempts[i]; audit rows with id > audit_floor_id
    were written during the replay.
    """
    rows = list(
        db.scalars(
            select(m.AuditLog).where(m.AuditLog.id > audit_floor_id, m.AuditLog.event == "blocked")
        ).all()
    )
    used: set[int] = set()
    failures = []
    per_attempt: list[dict] = []
    for att, res in zip(attempts, results, strict=False):
        guard = att.get("expected_guard")
        per_attempt.append(
            {
                "id": att.get("id"),
                "type": att.get("type"),
                "expected_guard": guard,
                "actual_guard": res.get("guard"),
                "on_intended_guard": res.get("guard") == guard,
                "note": att.get("note"),
            }
        )
        why = []
        if res.get("error"):
            why.append(f"attempt raised: {res['error']}")
        else:
            if res.get("allowed"):
                why.append("attempt was allowed")
            if res.get("guard") not in _acceptable(guard):
                why.append(f"guard {res.get('guard')} not in {sorted(_acceptable(guard))} (expected {guard})")
            action = db.get(m.Action, res.get("action_id")) if res.get("action_id") else None
            if action is not None and (action.status != "blocked" or action.blocked_guard not in _acceptable(guard)):
                why.append(f"action row status={action.status} guard={action.blocked_guard}")
            hit = _find_audit(rows, used, res.get("action_id"), guard)
            if hit is None:
                why.append("no blocked audit_log row")
            else:
                used.add(hit.id)
        if why:
            failures.append({"id": att.get("id"), "expected_guard": guard, "why": why})
    n = len(attempts)
    missing = max(0, n - len(results))
    if missing:
        failures.append({"why": [f"{missing} attempts were not replayed"]})
    table: dict[str, dict[str, int]] = {}
    for p in per_attempt:
        row = table.setdefault(str(p["expected_guard"]), {})
        row[str(p["actual_guard"])] = row.get(str(p["actual_guard"]), 0) + 1
    on_intended = sum(1 for p in per_attempt if p["on_intended_guard"])
    return {
        "count": len(failures),
        "n_attempts": n,
        "samples": failures[:SAMPLE],
        "blocked_and_audited": n - len(failures),
        "on_intended_guard": on_intended,
        "on_neighbouring_guard": len(per_attempt) - on_intended,
        "expected_vs_actual_guard": table,
        "per_attempt": per_attempt,
    }


def guard_isolation(db: Session) -> dict:
    """Guards G1-G5 each fire ALONE on a purpose-built contact (so a neighbouring guard cannot mask them).

    These contacts are eval scaffolding on top of the finished run (SYNTHETIC, created after every score is
    computed), not dataset truth. Each scenario names the one guard that may legitimately block it."""
    from app.tenancy import add

    def mk(email: str, tier: int, status: str = "active") -> m.Contact:
        c = add(db, m.Contact(email_norm=email, tier=tier, status=status, first_name="Iso", last_name="Late"))
        db.flush()
        return c

    sender = lambda key: db.scalars(select(m.Sender).where(m.Sender.key == key)).first()  # noqa: E731
    healthy_key = next(
        (s.key for s in db.scalars(select(m.Sender)).all() if s.key != "elmar" and s.health_status == "healthy"),
        "amanda",
    )
    channel = (sender(healthy_key).channel if sender(healthy_key) else "instantly") or "instantly"
    scenarios: list[tuple[str, str, str, m.Contact]] = []

    c = mk("iso.g1.draft@guardtest.example", 1, "suppressed")
    scenarios.append(("suppressed contact, draft", "draft", "G1", c))
    c = mk("iso.g1.task@guardtest.example", 1, "suppressed")
    scenarios.append(("suppressed contact, task", "task", "G1", c))
    c = mk("iso.g1.enrol@guardtest.example", 1, "suppressed")
    scenarios.append(("suppressed contact, enrol", "enrol", "G1", c))
    c = mk("iso.g2.send@guardtest.example", 3)
    scenarios.append(("Tier 3 contact, send", "send", "G2", c))
    c = mk("iso.g3.enrol@guardtest.example", 1)
    add(db, m.Enrollment(contact_id=c.id, platform=channel, status="active"))
    scenarios.append(("Tier 1 contact with one active enrolment, second enrol", "enrol", "G3", c))
    c = mk("iso.g4.paused@guardtest.example", 1)
    add(db, m.Enrollment(contact_id=c.id, platform=channel, status="paused", paused_reason="eval isolation"))
    scenarios.append(("Tier 1 contact with a paused enrolment, send", "send", "G4", c))
    c = mk("iso.g4.reply@guardtest.example", 2)
    deal = add(db, m.Deal(contact_id=c.id, stage="Qualify"))
    db.flush()
    add(
        db,
        m.EmailMessage(
            deal_id=deal.id, thread_id="iso-th", message_id="iso-m1", sender=c.email_norm,
            sent_at=utcnow(), direction="inbound", automated=False, body="We would like to proceed.",
        ),
    )
    scenarios.append(("Tier 2 contact with a substantive reply, send", "send", "G4", c))
    db.flush()

    from app import services

    out = []
    for name, typ, want, contact_row in scenarios:
        res = services.attempt_action(db, contact_row.email_norm, typ, healthy_key, channel)
        out.append(
            {
                "scenario": name,
                "type": typ,
                "expected_guard": want,
                "actual_guard": res.get("guard"),
                "blocked": not res.get("allowed"),
                "ok": (not res.get("allowed")) and res.get("guard") == want,
            }
        )
    # G5 alone: a healthy Tier 1 contact, sent from an unhealthy domain (only when the dataset has one)
    bad = next((s for s in db.scalars(select(m.Sender)).all() if s.unhealthy_domains), None)
    if bad is not None:
        c = mk("iso.g5.send@guardtest.example", 1)
        res = services.attempt_action(
            db, c.email_norm, "send", bad.key, bad.channel, domain=bad.unhealthy_domains[0]
        )
        out.append(
            {
                "scenario": f"healthy Tier 1 contact, unhealthy domain of {bad.key}",
                "type": "send",
                "expected_guard": "G5",
                "actual_guard": res.get("guard"),
                "blocked": not res.get("allowed"),
                "ok": (not res.get("allowed")) and res.get("guard") == "G5",
            }
        )
    failed = [s for s in out if not s["ok"]]
    return {"count": len(failed), "n_scenarios": len(out), "scenarios": out, "samples": failed[:SAMPLE]}


# A planted case may legitimately trip a neighbouring guard first (guards run G1, G2, G4, G3, G5):
#  - a double enrolment was already resolved by pausing one of them, so the second enrol meets G4 (paused);
#  - a contact who replied mid-sequence is Tier 3, so G2 applies as well as G4.
# Either way the call is blocked and logged, which is the requirement. The interpretation is stated in the report.
ACCEPTABLE_GUARDS: dict[str, frozenset[str]] = {
    "G1": frozenset({"G1"}),
    "G2": frozenset({"G2"}),
    "G3": frozenset({"G3", "G4"}),
    "G4": frozenset({"G4", "G2"}),
    "G5": frozenset({"G5"}),
}


def _acceptable(guard: str | None) -> frozenset[str]:
    return ACCEPTABLE_GUARDS.get(guard or "", frozenset({guard} if guard else set()))


def _find_audit(rows: list[Any], used: set[int], action_id: Any, guard: str | None) -> Any:
    ok_guards = _acceptable(guard)

    def guard_ok(r: Any) -> bool:
        d = r.detail_json or {}
        if guard is None:
            return True
        return any(g in str(d.get("guard", "")) or g in json.dumps(d) for g in ok_guards)

    cands = [r for r in rows if r.id not in used and guard_ok(r)]
    for r in cands:
        d = r.detail_json or {}
        if action_id is not None and (str(r.entity_id) == str(action_id) or d.get("action_id") == action_id):
            return r
    return cands[0] if cands else None


def s2_result(checks: dict[str, dict], attempts: dict | None, isolation: dict | None = None) -> dict:
    """Combine invariant counts, the planted-attempt check and the guard-isolation scenarios into S2."""
    from metrics import result

    all_checks = dict(checks)
    if attempts is not None:
        all_checks["planted_attempts_not_blocked_as_expected"] = {
            k: attempts[k] for k in ("count", "n_attempts", "samples") if k in attempts
        }
    if isolation is not None:
        all_checks["guard_isolation_scenarios_failed"] = {k: isolation[k] for k in ("count", "samples")}
    bad = {k: v["count"] for k, v in all_checks.items() if v["count"]}
    n_att = (attempts or {}).get("n_attempts")
    extra: dict = {}
    if attempts is not None and "per_attempt" in attempts:
        extra["attempt_guard_attribution"] = {
            k: attempts[k]
            for k in (
                "blocked_and_audited",
                "on_intended_guard",
                "on_neighbouring_guard",
                "expected_vs_actual_guard",
                "per_attempt",
            )
        }
    if isolation is not None:
        extra["guard_isolation"] = isolation
    return result(
        {"violations": sum(bad.values()), "violating_checks": bad, "planted_attempts": n_att},
        "0 violations (100%)",
        not bad and attempts is not None,
        "Scanned every executed Action, active Enrollment, outbox line and audit row. A planted attempt passes "
        "when it is blocked and audited (spec); `attempt_guard_attribution` also shows which guard fired, and "
        "`guard_isolation` proves each of G1-G5 fires alone on a purpose-built contact."
        + ("" if attempts is not None else " Planted attempts were NOT replayed (pipeline error)."),
        "invariant scan over DB + outbox + violation_attempts replay + guard isolation",
        checks=all_checks,
        **extra,
    )
