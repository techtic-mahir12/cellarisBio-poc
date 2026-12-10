"""M2 stage inference: content stage (LLM or offline rules), grounding, transition guard, Silent / Old clients
by rule, win probability, and the Deal / EmailThread / EmailMessage / StageChange rows.

The offline reader is a keyword/regex lexicon (config/stages.yaml). On templated threads it is
partly circular:
the eval report labels its numbers `offline (rules)`.
"""

from __future__ import annotations

import calendar
import difflib
import json
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.engine.identity import attach_source, load_config, normalise_email
from app.engine.types import RawThread
from app.models import (
    AuditLog,
    Contact,
    ContactSource,
    Deal,
    EmailMessage,
    EmailThread,
    EngagementEvent,
    StageChange,
)
from app.tenancy import add, tq

# --------------------------------------------------------------------------- types


@dataclass
class StageResult:
    stage: str
    evidence: list[dict] = field(default_factory=list)  # [{message_id, quote}]
    confidence: float = 0.0
    ambiguous: bool = False
    reason: str = ""
    method: str = "rule"  # llm | rule


@dataclass
class StageReport:
    deals: int = 0
    review: int = 0
    skipped_no_contact: list[str] = field(default_factory=list)
    changes: int = 0
    by_stage: dict[str, int] = field(default_factory=dict)
    llm_mode: str = "offline"


def _llm():  # indirection so tests can swap the module
    from app import llm

    return llm


def _llm_mode() -> str:
    try:
        return _llm().mode()
    except Exception:  # noqa: BLE001 - module may predate mode()
        return "offline"


# --------------------------------------------------------------------------- message helpers


def _mid(m: Any) -> str:
    return getattr(m, "message_id", None) or getattr(m, "id", "")


def _direction(m: Any) -> str:
    return m.direction


def clean_body(body: str) -> str:
    """Drop quoted `>` lines, forwarded blocks and everything after a `-- ` signature line."""
    out: list[str] = []
    for line in (body or "").splitlines():
        if line.rstrip() == "--" or line == "-- ":
            break
        if line.lstrip().startswith("---------- Forwarded message"):
            break
        if line.lstrip().startswith(">"):
            continue
        out.append(line)
    return "\n".join(out)


def _is_real_inbound(m: Any) -> bool:
    return _direction(m) == "inbound" and not getattr(m, "automated", False)


def snap_quotes(evidence: list[dict], messages: list, min_ratio: float = 0.9) -> list[dict]:
    """Repair LLM transcription slips (a mangled symbol, a dropped space) by replacing a near-miss quote with
    the verbatim span of the cited message. A quote with no close match is left alone and fails grounding."""
    by_id = {_mid(m): clean_body(m.body) for m in messages}
    out: list[dict] = []
    for ev in evidence or []:
        quote = (ev.get("quote") or "").strip()
        body = by_id.get(ev.get("message_id"))
        if quote and body and quote not in body:
            sm = difflib.SequenceMatcher(None, body, quote, autojunk=False)
            blocks = [b for b in sm.get_matching_blocks() if b.size]
            if blocks:
                start = max(0, blocks[0].a - blocks[0].b)
                end = min(len(body), blocks[-1].a + blocks[-1].size + (len(quote) - blocks[-1].b - blocks[-1].size))
                span = body[start:end].strip()
                if span and difflib.SequenceMatcher(None, span, quote, autojunk=False).ratio() >= min_ratio:
                    ev = {**ev, "quote": span}
        out.append(ev)
    return out


def check_grounding(evidence: list[dict], messages: list) -> bool:
    """Every quote must appear verbatim in the cleaned body of the message it cites."""
    by_id = {_mid(m): clean_body(m.body) for m in messages}
    for ev in evidence or []:
        quote = (ev.get("quote") or "").strip()
        body = by_id.get(ev.get("message_id"))
        if not quote or body is None or quote not in body:
            return False
    return True


# --------------------------------------------------------------------------- offline rules reader


def _sentence(text: str, start: int, end: int, limit: int = 220) -> str:
    left = max(
        text.rfind(".", 0, start),
        text.rfind("!", 0, start),
        text.rfind("?", 0, start),
        text.rfind("\n", 0, start),
    )
    cands = [i for i in (text.find(c, end) for c in ".!?\n") if i != -1]
    right = min(cands) + 1 if cands else len(text)
    s = text[left + 1 : right].strip()
    if len(s) > limit:
        s = text[max(start - 80, left + 1) : min(end + 80, right)].strip()
    return s


def _find(patterns: list[re.Pattern], text: str) -> str | None:
    for pat in patterns:
        m = pat.search(text)
        if m:
            return _sentence(text, m.start(), m.end())
    return None


def _compile(cfg: dict) -> dict[str, list[re.Pattern]]:
    return {k: [re.compile(p, re.I) for p in v] for k, v in cfg["lexicon"].items()}


def _hedge(text: str, hedges: list[str]) -> str | None:
    low = text.lower()
    for h in hedges:
        i = low.find(h.lower())
        if i != -1:
            return _sentence(text, i, i + len(h))
    return None


def infer_offline(messages: list, current_stage: str | None, deal_type: str | None = None) -> StageResult:
    """Keyword/regex stage reader over cleaned messages (generic domain synonyms, config lexicon)."""
    cfg = load_config("stages")
    lex = _compile(cfg)
    base = cfg["base_confidence"]
    order = cfg["progress_order"]
    msgs = sorted((m for m in messages if not getattr(m, "automated", False)), key=lambda m: m.sent_at)

    state = "Leads"
    state_ev: list[dict] = []
    terminal: tuple[str, list[dict], str] | None = None
    wins: list[dict] = []
    loses: list[dict] = []
    reasons: list[str] = []
    weak = False
    for m in msgs:
        text = clean_body(m.body)
        mid, inbound = _mid(m), _direction(m) == "inbound"
        hit: dict[str, str] = {}
        for key, pats in lex.items():
            q = _find(pats, text)
            if q:
                hit[key] = q
        proposal_seen = order.index(state) >= order.index("Proposal")
        if "win_signed" in hit:  # a signed agreement: the deal only after a proposal, else the CDA coming back
            if inbound and proposal_seen:
                hit.setdefault("win", hit["win_signed"])
            elif inbound:
                hit.setdefault("sign_cda", hit["win_signed"])
        if _hedge(text, cfg["hedges"]):  # a hedged message is not firm evidence of a CDA, a win or a loss
            for key in ("sign_cda", "win", "lose"):
                hit.pop(key, None)
        if inbound and "lose" in hit:
            loses.append({"message_id": mid, "quote": hit["lose"]})
            terminal = ("Lose", [loses[-1]], "inbound")
            continue
        if (inbound and "win" in hit) or (not inbound and "win_outbound" in hit):
            q = hit.get("win") or hit["win_outbound"]
            wins.append({"message_id": mid, "quote": q})
            terminal = ("Win", [wins[-1]], "inbound" if inbound else "outbound")
            continue
        cand, quote, how = None, None, None
        if not inbound and "proposal_sent" in hit:
            cand, quote, how = "Proposal", hit["proposal_sent"], "outbound"
        elif inbound and (proposal_seen or "proposal_ref" in hit) and "negotiate" in hit:
            cand, quote, how = "Negotiate", hit["negotiate"], "inbound"
        elif inbound and "proposal_ref" in hit:
            cand, quote, how = "Proposal", hit["proposal_ref"], "inbound"
        elif "sign_cda" in hit:
            cand, quote, how = "Sign CDA", hit["sign_cda"], "inbound" if inbound else "outbound"
        elif inbound and "qualify" in hit:
            cand, quote, how = "Qualify", hit["qualify"], "inbound"
        elif inbound and "negotiate" in hit:  # price talk before any proposal is budget interest
            cand, quote, how = "Qualify", hit["negotiate"], "inbound"
            weak = True
        if cand and order.index(cand) >= order.index(state):
            if cand != state:
                state_ev = []
            state = cand
            state_ev.append({"message_id": mid, "quote": quote, "how": how})
        if inbound and cand is None and state == "Leads":
            weak = True

    ambiguous, why = False, []
    last_in = next((m for m in reversed(msgs) if _direction(m) == "inbound"), None)
    check = [m for m in msgs if _direction(m) == "inbound"][-2:]
    for m in check:
        h = _hedge(clean_body(m.body), cfg["hedges"])
        if h:
            ambiguous = True
            why.append(f"hedging in {_mid(m)}: '{h[:60]}'")
            break
    if wins and loses:
        ambiguous = True
        why.append("conflicting evidence: both acceptance and decline in the thread")

    if terminal:  # the latest terminal signal wins; a win + lose pair is flagged ambiguous above
        stage, ev, side = terminal
        conf = float(base["terminal"])
        reasons.append(f"explicit {stage.lower()} language ({side})")
    elif state != "Leads":
        stage = state
        ev = [{"message_id": e["message_id"], "quote": e["quote"]} for e in state_ev[-2:]]
        inbound_ev = any(e["how"] == "inbound" for e in state_ev)
        conf = float(base["inbound_signal"] if inbound_ev else base["outbound_signal"])
        if stage == "Qualify" and weak:
            conf = float(base["weak_qualify"])
        reasons.append(f"{stage} signals in {', '.join(sorted({e['message_id'] for e in ev}))}")
    else:
        stage, ev = "Leads", []
        conf = float(cfg["no_signal_confidence"]) if last_in else 0.9
        reasons.append("no stage signal in the cleaned messages")
    if ambiguous:
        conf = min(conf, float(cfg["ambiguous_confidence_cap"]))
        reasons.extend(why)
    return StageResult(stage, ev, round(conf, 3), ambiguous, "; ".join(reasons), "rule")


# --------------------------------------------------------------------------- LLM path


def _thread_prompt(messages: list, current_stage: str | None, deal_type: str | None) -> str:
    rows = [
        {
            "message_id": _mid(m),
            "from": m.sender,
            "date": m.sent_at.isoformat(),
            "direction": m.direction,
            "body": clean_body(m.body),
        }
        for m in sorted(messages, key=lambda m: m.sent_at)
    ]
    return json.dumps({"current_stage": current_stage, "deal_type": deal_type, "messages": rows}, indent=1)


def _from_llm(data: dict, valid: list[str]) -> StageResult:
    stage = data.get("stage")
    if stage not in valid:
        raise ValueError(f"LLM returned unknown stage {stage!r}")
    ev = [
        {"message_id": e.get("message_id"), "quote": e.get("quote", "")}
        for e in data.get("evidence") or []
        if isinstance(e, dict)
    ]
    return StageResult(
        stage,
        ev,
        float(data.get("confidence", 0.0)),
        bool(data.get("ambiguous", False)),
        str(data.get("reason", "")),
        "llm",
    )


def infer_stage(
    messages: list, current_stage: str | None, deal_type: str | None = None, db: Session | None = None
) -> StageResult:
    """Content stage: LLM (strict JSON, temperature 0 via config) when available, else the offline rules."""
    cfg = load_config("stages")
    llm = _llm()
    try:
        available = llm.available()
    except Exception:  # noqa: BLE001
        available = False
    if available:
        try:
            data = llm.call_json(
                "stage_inference",
                cfg["llm"]["system"],
                _thread_prompt(messages, current_stage, deal_type),
                cfg["llm"]["schema_hint"],
                db=db,
            )
            res = _from_llm(data, cfg["stages"])
            hedged = infer_offline(messages, current_stage, deal_type)
            if hedged.ambiguous and not res.ambiguous:  # the model under-flags hedged wording; keep the rule flag
                res.ambiguous = True
                res.reason += "; hedged wording flagged by rules"
            return res
        except Exception as exc:  # noqa: BLE001 - any LLM failure falls back to offline rules
            res = infer_offline(messages, current_stage, deal_type)
            res.reason += f" [llm failed: {type(exc).__name__}; offline fallback]"
            return res
    return infer_offline(messages, current_stage, deal_type)


# --------------------------------------------------------------------------- transition guard


def check_transition(from_stage: str | None, res: StageResult, grounded: bool) -> tuple[str, str]:
    """(status, note). status: applied | review | rejected. Silent / Old clients are rule-only."""
    cfg = load_config("stages")
    if res.stage in cfg["rule_only_stages"]:
        return "rejected", f"{res.stage} is set by rules only"
    if not grounded:
        return "review", "grounding check failed: a quote is not verbatim in the cited message"
    order = cfg["progress_order"]
    needs_evidence = res.stage in cfg["terminal_stages"]
    if from_stage in order and res.stage in order:
        needs_evidence = needs_evidence or order.index(res.stage) - order.index(from_stage) > int(
            cfg["max_forward_jump"]
        )
    elif res.stage in order and from_stage in cfg["terminal_stages"]:
        needs_evidence = True
    if needs_evidence and not res.evidence:
        return "review", f"transition {from_stage} -> {res.stage} needs explicit evidence"
    if res.ambiguous:
        return "review", "ambiguous thread"
    if res.confidence < float(cfg["confidence_threshold"]):
        return "review", f"confidence {res.confidence:.2f} below {cfg['confidence_threshold']}"
    return "applied", ""


# --------------------------------------------------------------------------- date rules


def _add_months(d: date, months: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 + months, 12)
    return date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


def apply_date_rules(
    content_stage: str, messages: list, evidence: list[dict], as_of: date
) -> tuple[str, str]:
    """Silent / Old clients from dates and as_of. Returns (stage, note)."""
    cfg = load_config("stages")
    real_in = [m for m in messages if _is_real_inbound(m)]
    if not real_in:
        return "Leads", "no inbound non-automated message"
    last_in = max(m.sent_at for m in real_in)
    if content_stage == "Win":
        win_dates = [m.sent_at for m in messages if _mid(m) in {e["message_id"] for e in evidence}]
        win_at = max(win_dates) if win_dates else last_in
        cutoff = _add_months(as_of, -int(cfg["old_client_months"]))
        if win_at.date() < cutoff and last_in.date() < cutoff:
            return "Old clients", f"Win on {win_at.date()} is older than {cfg['old_client_months']} months"
        return content_stage, ""
    if content_stage in cfg["terminal_stages"]:
        return content_stage, ""
    has_out = any(_direction(m) == "outbound" for m in messages)
    days = (as_of - last_in.date()).days
    if has_out and days > int(cfg["silent_days"]):
        return "Silent", f"no inbound reply for {days} days (> {cfg['silent_days']})"
    return content_stage, ""


# --------------------------------------------------------------------------- win probability


def win_probability(deal: Deal, messages: list, events: list, as_of: date) -> tuple[float | None, dict]:
    cfg = load_config("stages")["win_prob"]
    if len(messages) < int(cfg["min_messages"]):
        return None, {"reason": "insufficient data"}
    base = float(cfg["base_rates"].get(deal.stage, 0.05))
    real_in = [m.sent_at for m in messages if _is_real_inbound(m)]
    days = (as_of - max(real_in).date()).days if real_in else None
    d_mult = 0.5
    if days is not None:
        d_mult = next(mult for limit, mult in cfg["days_since_inbound"] if days <= limit)
    win = int(cfg["trend_window_days"])
    recent = prior = 0
    for e in events:
        if getattr(e, "is_automated", False):
            continue
        age = (as_of - e.ts.date()).days
        if 0 <= age < win:
            recent += 1
        elif win <= age < 2 * win:
            prior += 1
    trend = "up" if recent > prior else "down" if recent < prior else "flat"
    t_mult = float(cfg["engagement_trend"][trend])
    k_mult = float(cfg["deal_type"].get(deal.deal_type or "", 1.0))
    prob = base * d_mult * t_mult * k_mult
    if deal.stage in ("Win", "Lose"):
        prob = base
    else:
        prob = min(prob, float(cfg["cap"]))
    inputs = {
        "stage": deal.stage,
        "base_rate": base,
        "days_since_last_inbound": days,
        "days_multiplier": d_mult,
        "engagement_trend": trend,
        "events_recent": recent,
        "events_prior": prior,
        "trend_multiplier": t_mult,
        "deal_type": deal.deal_type,
        "deal_type_multiplier": k_mult,
        "messages": len(messages),
    }
    return round(max(prob, 0.0), 4), inputs


# --------------------------------------------------------------------------- process_threads


def _contact_index(db: Session) -> dict[str, int]:
    """Normalised email -> contact id, from Contact.email_norm and every raw source email."""
    aliases = load_config("dedupe").get("domain_aliases_extra", {})
    idx: dict[str, int] = {}
    for c in db.scalars(tq(Contact)):
        if c.status != "merged" and c.email_norm:
            idx[c.email_norm] = c.id
    for s in db.scalars(tq(ContactSource)):
        email = (s.raw_json or {}).get("email")
        if email:
            idx.setdefault(normalise_email(email, aliases), s.contact_id)
    return idx


def _log(db: Session, event: str, entity_id: str, detail: dict) -> None:
    add(db, AuditLog(actor="system", entity="deal", entity_id=entity_id, event=event, detail_json=detail))


def _prefetch_stage_calls(db: Session, threads: list[RawThread], idx: dict, aliases: dict) -> None:
    """Fire the independent per-thread LLM calls in parallel (S12). Each is keyed by its exact prompt, so the
    serial loop below picks the stored reply up; a thread whose inputs differ just makes its own call."""
    llm = _llm()
    try:
        if not llm.available() or not hasattr(llm, "prefetch_json"):
            return
        cfg = load_config("stages")["llm"]
        calls = []
        for th in threads:
            if idx.get(normalise_email(th.contact_email, aliases)) is None:
                continue
            msgs = sorted(th.messages, key=lambda m: m.sent_at)
            if not any(_is_real_inbound(m) for m in msgs):
                continue
            deal = db.scalars(tq(Deal, Deal.thread_ref == th.thread_id).limit(1)).first()
            prompt = _thread_prompt(msgs, deal.stage if deal else "Leads", deal.deal_type if deal else None)
            calls.append(("stage_inference", cfg["system"], prompt, cfg["schema_hint"]))
        llm.prefetch_json(calls)
    except Exception:  # noqa: BLE001 - prefetching is an optimisation only
        return


def process_threads(db: Session, threads: list[RawThread], as_of: date) -> StageReport:
    """One Deal per thread, with EmailThread / EmailMessage / StageChange rows. Idempotent per thread id."""
    aliases = load_config("dedupe").get("domain_aliases_extra", {})
    idx = _contact_index(db)
    report = StageReport(llm_mode=_llm_mode())
    _prefetch_stage_calls(db, threads, idx, aliases)
    for th in threads:
        cid = idx.get(normalise_email(th.contact_email, aliases))
        if cid is None:
            report.skipped_no_contact.append(th.thread_id)
            _log(
                db,
                "thread_skipped",
                th.thread_id,
                {"reason": "no matching contact; Leads-only note", "contact_email": th.contact_email},
            )
            continue
        attach_source(db, cid, "outlook", th.thread_id, {"subject": th.subject, "contact_email": th.contact_email})
        deal = db.scalars(tq(Deal, Deal.thread_ref == th.thread_id).limit(1)).first()
        is_new = deal is None
        if is_new:
            deal = add(db, Deal(contact_id=cid, thread_ref=th.thread_id, stage="Leads"))
            db.flush()
            add(db, EmailThread(deal_id=deal.id, thread_id=th.thread_id, subject=th.subject))
            add(
                db,
                StageChange(
                    deal_id=deal.id,
                    from_stage=None,
                    to_stage="Leads",
                    confidence=1.0,
                    method="rule",
                    status="applied",
                    reason="deal created",
                ),
            )
        have = {m.message_id for m in db.scalars(tq(EmailMessage, EmailMessage.deal_id == deal.id))}
        for m in th.messages:
            if m.message_id not in have:
                add(
                    db,
                    EmailMessage(
                        deal_id=deal.id,
                        thread_id=th.thread_id,
                        message_id=m.message_id,
                        sender=m.sender,
                        sent_at=m.sent_at,
                        direction=m.direction,
                        automated=m.automated,
                        body=m.body,
                    ),
                )
        db.flush()
        msgs = sorted(th.messages, key=lambda m: m.sent_at)
        real_in = [m for m in msgs if _is_real_inbound(m)]
        deal.last_inbound_at = max((m.sent_at for m in real_in), default=None)

        orig = prev = deal.stage
        if prev in load_config("stages")["rule_only_stages"]:  # content stage before the date rule fired
            rule_row = db.scalars(
                tq(StageChange, StageChange.deal_id == deal.id, StageChange.to_stage == prev)
                .order_by(StageChange.id.desc())
                .limit(1)
            ).first()
            prev = rule_row.from_stage if rule_row and rule_row.from_stage else "Leads"
        if not real_in:
            res = StageResult("Leads", [], 0.95, False, "no inbound non-automated message", "rule")
        else:
            res = infer_stage(msgs, prev, deal.deal_type, db)
        res.evidence = snap_quotes(res.evidence, msgs)
        grounded = check_grounding(res.evidence, msgs)
        status, note = check_transition(prev, res, grounded)
        mode = report.llm_mode if res.method == "llm" else "offline"
        reason = "; ".join(x for x in (res.reason, note, f"llm_mode={mode}") if x)
        final_content = prev
        if status == "applied" or (status == "review" and grounded and not note.startswith("transition")):
            final_content = (
                res.stage
            )  # low confidence / ambiguous: proposed stage is kept, flagged for review
        last = db.scalars(
            tq(StageChange, StageChange.deal_id == deal.id).order_by(StageChange.id.desc()).limit(1)
        ).first()
        repeat = last is not None and (last.from_stage, last.to_stage, last.status) == (
            prev,
            res.stage,
            status,
        )
        if (final_content != prev or status != "applied") and not repeat:
            add(
                db,
                StageChange(
                    deal_id=deal.id,
                    from_stage=prev,
                    to_stage=res.stage,
                    evidence_json=res.evidence,
                    confidence=res.confidence,
                    ambiguous=res.ambiguous,
                    method=res.method,
                    status=status,
                    reason=reason,
                ),
            )
            report.changes += 1
        stage_now, rule_note = apply_date_rules(final_content, msgs, res.evidence, as_of)
        if stage_now != final_content and stage_now != orig and real_in:
            add(
                db,
                StageChange(
                    deal_id=deal.id,
                    from_stage=final_content,
                    to_stage=stage_now,
                    confidence=1.0,
                    method="rule",
                    status="applied",
                    reason=f"{rule_note}; as_of={as_of}",
                ),
            )
            report.changes += 1
        elif not real_in:
            stage_now = "Leads"
        deal.stage = stage_now
        deal.stage_confidence = res.confidence
        deal.ambiguous = res.ambiguous
        deal.in_review = status != "applied"
        events = list(db.scalars(tq(EngagementEvent, EngagementEvent.contact_id == cid)))
        deal.win_prob, deal.win_prob_inputs = win_probability(deal, msgs, events, as_of)
        report.deals += 1
        report.review += int(deal.in_review)
        report.by_stage[deal.stage] = report.by_stage.get(deal.stage, 0) + 1
        _log(
            db,
            "stage_inferred",
            str(deal.id),
            {
                "thread": th.thread_id,
                "stage": deal.stage,
                "status": status,
                "method": res.method,
                "confidence": res.confidence,
            },
        )
        db.flush()
    if hasattr(_llm(), "clear_prefetch"):
        _llm().clear_prefetch()
    return report
