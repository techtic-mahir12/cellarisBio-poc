"""Workflows W1-W5: the rules of contracts section 3 ("Workflow expected actions"), run on DB state.

An action's identity is `(workflow, contact, type, key)`; an identical existing action is never duplicated.
Everything is created with status `proposed`; nothing is executed here (approval goes through services).
"""

from __future__ import annotations

import importlib
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app import config_store
from app.models import (
    Action,
    ChatSession,
    ConferenceLead,
    Contact,
    ContactSource,
    Deal,
    EngagementEvent,
    Suppression,
)
from app.tenancy import add, tq

WORKFLOWS = ("W1", "W2", "W3", "W4", "W5")


def _dep(name: str) -> Any:
    return importlib.import_module(f"app.engine.{name}")


def resolve_name(name: str, cfg: dict) -> str:
    key = name.strip()
    if key.upper() in WORKFLOWS:
        return key.upper()
    alias = (cfg.get("aliases") or {}).get(key.lower())
    if alias:
        return alias
    raise ValueError(f"unknown workflow {name!r}; use W1..W5 or {sorted((cfg.get('aliases') or {}))}")


class _Ctx:
    """Shared state of one workflow run."""

    def __init__(self, db: Session, workflow: str, cfg: dict) -> None:
        self.db, self.workflow, self.cfg = db, workflow, cfg
        self.tiers = set(cfg.get("eligible_tiers", [1, 2]))
        self.suppressed = {s.email_norm for s in db.scalars(tq(Suppression)).all()}
        self.existing = {
            (a.contact_id, a.type, a.key) for a in db.scalars(tq(Action, Action.workflow == workflow)).all()
        }
        self.created: list[Action] = []
        self.duplicates = 0
        self.errors: list[str] = []
        self.pending: list[tuple] = []  # drafts written together at the end, LLM requests in parallel

    def is_suppressed(self, c: Contact) -> bool:
        return c.status == "suppressed" or c.email_norm in self.suppressed

    def eligible(self, c: Contact) -> bool:
        return c.status == "active" and not self.is_suppressed(c) and c.tier in self.tiers

    def latest_deal(self, contact_id: int) -> Deal | None:
        return self.db.scalars(tq(Deal, Deal.contact_id == contact_id).order_by(Deal.id.desc())).first()

    def propose(
        self,
        c: Contact,
        atype: str,
        key: str,
        reason: str,
        evidence: list[dict],
        payload: dict | None = None,
        voice: str | None = None,
    ) -> Action | None:
        if self.is_suppressed(c):
            return None
        ident = (c.id, atype, key)
        if ident in self.existing:
            self.duplicates += 1
            return None
        deal = self.latest_deal(c.id)
        channel = {"draft": "outlook", "task": "outlook", "linkedin_task": "linkedin"}.get(
            atype, c.primary_platform
        )
        sender = "elmar" if atype in ("draft", "task", "linkedin_task") else c.sender_key
        action = add(
            self.db,
            Action(
                contact_id=c.id,
                deal_id=deal.id if deal else None,
                type=atype,
                tier=c.tier,
                status="proposed",
                reason=reason,
                evidence_json=evidence,
                workflow=self.workflow,
                key=key,
                payload_json={"sender_key": sender, "channel": channel, **(payload or {})},
            ),
        )
        self.db.flush()
        self.existing.add(ident)
        self.created.append(action)
        if voice:
            self.pending.append((action, c, deal, voice, evidence))
        return action

    def _draft(self, action: Action, c: Contact, deal: Deal | None, voice: str, evidence: list[dict]) -> None:
        try:
            drafting = _dep("drafting")
            drafting.draft_for(
                self.db,
                c.id,
                deal.id if deal else None,
                voice,
                {"workflow": self.workflow, "evidence": evidence},
                action_id=action.id,
            )
        except Exception as exc:  # the action still stands; the reviewer sees there is no draft yet
            self.errors.append(f"draft for contact {c.id}: {type(exc).__name__}: {exc}")
            action.payload_json = {**action.payload_json, "draft_error": str(exc)}

    def write_drafts(self) -> None:
        jobs = [(c.id, deal.id if deal else None, voice,
                 {"workflow": self.workflow, "evidence": evidence}) for _, c, deal, voice, evidence in self.pending]
        try:
            _dep("drafting").prefetch_drafts(self.db, jobs)
        except Exception:  # noqa: BLE001 - optimisation only
            pass
        for action, c, deal, voice, evidence in self.pending:
            self._draft(action, c, deal, voice, evidence)
        self.pending = []
        try:
            from app import llm

            getattr(llm, "clear_prefetch", lambda: None)()
        except Exception:  # noqa: BLE001
            pass

    def summary(self, extra: dict | None = None) -> dict:
        self.write_drafts()
        by_type = Counter(a.type for a in self.created)
        return {
            "workflow": self.workflow,
            "created": len(self.created),
            "duplicates_skipped": self.duplicates,
            "by_type": dict(by_type),
            "action_ids": [a.id for a in self.created],
            "errors": self.errors,
            **(extra or {}),
        }


def _contacts(db: Session, ids: set[int] | None = None) -> dict[int, Contact]:
    rows = db.scalars(tq(Contact, Contact.status != "merged")).all()
    return {c.id: c for c in rows if ids is None or c.id in ids}


def _real_events(
    db: Session, types: tuple[str, ...], platforms: list[str] | None = None, campaign_ext: str | None = None
) -> list[EngagementEvent]:
    q = tq(
        EngagementEvent,
        EngagementEvent.type.in_(types),
        EngagementEvent.is_automated.is_(False),
        EngagementEvent.contact_id.is_not(None),
    )
    if platforms:
        q = q.where(EngagementEvent.platform.in_(platforms))
    rows = db.scalars(q).all()
    if campaign_ext:
        from app.models import Campaign

        cids = {c.id for c in db.scalars(tq(Campaign, Campaign.external_id == campaign_ext)).all()}
        rows = [r for r in rows if r.campaign_id in cids]
    return rows


def _w1(db: Session, ctx: _Ctx, params: dict, dataset_dir: str | Path = "", bundle: Any = None) -> dict:
    cfg = {**ctx.cfg.get("w1", {}), **params}
    scoped = {
        r[0]
        for r in db.query(ContactSource.contact_id)
        .filter(ContactSource.platform.in_(["apollo", "instantly"]))
        .all()
    }
    # Spec W1 step "enrich (stub)": fixed lookup table, fills empty fields only (idempotent).
    table = (bundle or _bundle(dataset_dir)).enrichment if (bundle or dataset_dir) else {}
    enrich_report = _dep("enrichment").apply(db, table, scoped)
    contacts = _contacts(db, scoped)
    clicks: Counter = Counter()
    replies: Counter = Counter()
    for e in _real_events(db, ("click", "reply"), cfg.get("activity_platforms")):
        (clicks if e.type == "click" else replies)[e.contact_id] += 1
    n_enrol = 0
    for c in sorted(contacts.values(), key=lambda x: x.email_norm):
        if ctx.eligible(c) and c.bucket_key:
            ev = [
                {
                    "rule": "W1",
                    "detail": "eligible Apollo/Instantly contact",
                    "tier": c.tier,
                    "bucket_key": c.bucket_key,
                }
            ]
            if ctx.propose(c, "enrol", c.bucket_key, "W1: eligible contact, enrol in its bucket", ev):
                n_enrol += 1
    w = cfg.get("reply_weight", 3)
    ranked = sorted(
        (c for c in contacts.values() if ctx.eligible(c) and (clicks[c.id] + replies[c.id]) > 0),
        key=lambda c: (-(clicks[c.id] + w * replies[c.id]), c.email_norm),
    )[: cfg.get("top_n", 10)]
    for c in ranked:
        ev = [
            {
                "rule": "W1 top engaged",
                "real_clicks": clicks[c.id],
                "real_replies": replies[c.id],
                "score": clicks[c.id] + w * replies[c.id],
            }
        ]
        ctx.propose(c, "task", cfg.get("task_kind", "follow_up"), "W1: top engaged prospect, follow up", ev)
        ctx.propose(
            c,
            "linkedin_task",
            cfg.get("linkedin_key", "linkedin"),
            "W1: top engaged prospect, LinkedIn touch (task only)",
            ev,
        )
        if c.tier in cfg.get("draft_tiers", [2]):
            ctx.propose(
                c,
                "draft",
                cfg.get("draft_voice", "elmar"),
                "W1: Tier 2 top engaged prospect, Elmar draft",
                ev,
                voice=cfg.get("draft_voice", "elmar"),
            )
    return ctx.summary(
        {
            "scope_contacts": len(contacts),
            "top_ranked": [c.email_norm for c in ranked],
            "enrichment": enrich_report,
        }
    )


def _w2(db: Session, ctx: _Ctx, params: dict) -> dict:
    cfg = {**ctx.cfg.get("w2", {}), **params}
    camp = cfg.get("campaign", "ses_1")
    ses_ids = {r[0] for r in db.query(ContactSource.contact_id).filter(ContactSource.platform == "ses").all()}
    clicks = Counter(
        e.contact_id for e in _real_events(db, ("click",), None, camp) if e.contact_id in ses_ids
    )
    contacts = _contacts(db, set(clicks))
    for c in sorted(contacts.values(), key=lambda x: x.email_norm):
        if ctx.eligible(c):
            ev = [{"rule": "W2", "campaign": camp, "real_clicks": clicks[c.id]}]
            ctx.propose(
                c,
                "enrol",
                cfg.get("key", f"ses_followup|{camp}|apollo"),
                f"W2: real click on {camp}, follow-up sequence",
                ev,
            )
    return ctx.summary({"clickers": len(contacts)})


def _w3(db: Session, ctx: _Ctx, params: dict) -> dict:
    cfg = {**ctx.cfg.get("w3", {}), **params}
    evs = db.scalars(
        tq(
            EngagementEvent,
            EngagementEvent.platform == "zoom",
            EngagementEvent.type.in_(["attend", "no_show", "qa"]),
            EngagementEvent.contact_id.is_not(None),
        )
    ).all()
    attended = {e.contact_id for e in evs if e.type == "attend"}
    noshow = {e.contact_id for e in evs if e.type == "no_show"} - attended
    askers = {e.contact_id for e in evs if e.type == "qa"}
    contacts = _contacts(db, attended | noshow | askers)
    for cid in sorted(attended | noshow, key=lambda i: contacts[i].email_norm if i in contacts else ""):
        c = contacts.get(cid)
        if c and ctx.eligible(c) and c.bucket_key:
            ctx.propose(
                c,
                "enrol",
                c.bucket_key,
                "W3: webinar " + ("attendee" if cid in attended else "no-show"),
                [{"rule": "W3", "webinar": "attended" if cid in attended else "no_show"}],
            )
    for cid in sorted(askers, key=lambda i: contacts[i].email_norm if i in contacts else ""):
        c = contacts.get(cid)
        if c is None:
            continue
        ev = [
            {
                "rule": "W3 Q&A",
                "questions": [
                    e.payload_json.get("question") for e in evs if e.type == "qa" and e.contact_id == cid
                ][:3],
            }
        ]
        ctx.propose(c, "task", cfg.get("qa_task_kind", "qa_follow_up"), "W3: webinar Q&A asker", ev)
        ctx.propose(
            c,
            "draft",
            cfg.get("draft_voice", "elmar"),
            "W3: webinar Q&A asker, Elmar draft",
            ev,
            voice=cfg.get("draft_voice", "elmar"),
        )
    return ctx.summary({"attendees": len(attended), "no_shows": len(noshow), "qa_askers": len(askers)})


def _bundle(dataset_dir: str | Path) -> Any:
    return _dep("adapters").load_bundle(dataset_dir)


def _split_name(name: str) -> tuple[str, str]:
    parts = (name or "").replace(",", " ").split()
    return (parts[0], " ".join(parts[1:])) if parts else ("", "")


def _find_contact(db: Session, email_norm: str, extracted: dict) -> Contact | None:
    c = db.scalars(tq(Contact, Contact.email_norm == email_norm, Contact.status != "merged")).first()
    if c is not None:
        return c
    try:
        cid = _dep("conference").match_contact(db, extracted)
    except Exception:
        cid = None
    return db.get(Contact, cid) if cid else None


def _w4(db: Session, ctx: _Ctx, dataset_dir: str | Path, params: dict, bundle: Any = None) -> dict:
    cfg = {**ctx.cfg.get("w4", {}), **params}
    identity, suppression, routing = _dep("identity"), _dep("suppression"), _dep("routing")
    bundle = bundle or _bundle(dataset_dir)
    rows = [] if cfg.get("uploads_only") else (bundle.conference or {}).get("csv_rows", [])
    try:
        _dep("conference").rows_to_leads(db, rows)
    except Exception as exc:
        ctx.errors.append(f"rows_to_leads: {type(exc).__name__}: {exc}")
    uploaded = []  # photo/card leads extracted by the vision model and not yet turned into actions
    for lead in db.scalars(tq(ConferenceLead).order_by(ConferenceLead.id)):
        ex = lead.extracted_json or {}
        if lead.image_ref.startswith("csv:") or ex.get("w4_done") or not ex.get("email"):
            continue
        rows = [*rows, {"row_id": f"img_{lead.id}", "name": ex.get("name"), "email": ex.get("email"),
                        "affiliation": ex.get("affiliation"), "research_topic": ex.get("research_topic")}]
        uploaded.append(lead)
    met: list[tuple[Contact, dict]] = []
    suppressed_rows = 0
    for row in rows:
        email_norm = identity.normalise_email(row.get("email", ""), bundle.domain_aliases)
        extracted = {
            "name": row.get("name"),
            "email": row.get("email"),
            "affiliation": row.get("affiliation"),
            "research_topic": row.get("research_topic"),
        }
        c = _find_contact(db, email_norm, extracted)
        is_supp = ctx.is_suppressed(c) if c is not None else email_norm in ctx.suppressed
        if is_supp:
            if c is None:
                first, last = _split_name(row.get("name", ""))
                c = add(
                    db,
                    Contact(
                        email_norm=email_norm,
                        first_name=first,
                        last_name=last,
                        status="suppressed",
                        research_focus=row.get("research_topic"),
                    ),
                )
                db.flush()
            if c.email_norm not in ctx.suppressed:
                suppression.suppress(db, c.email_norm, "opt_out", "conference")
                ctx.suppressed.add(c.email_norm)
            c.status = "suppressed"
            suppressed_rows += 1
            continue
        if c is None:
            first, last = _split_name(row.get("name", ""))
            c = add(
                db,
                Contact(
                    email_norm=email_norm,
                    first_name=first,
                    last_name=last,
                    status="active",
                    research_focus=row.get("research_topic"),
                ),
            )
            db.flush()
        has_event = db.scalars(
            tq(EngagementEvent, EngagementEvent.contact_id == c.id, EngagementEvent.platform == "conference")
        ).first()
        if has_event is None:
            add(
                db,
                EngagementEvent(
                    contact_id=c.id,
                    external_id=f"conf_{row.get('row_id')}",
                    platform="conference",
                    type="attend",
                    ts=datetime.combine(bundle.as_of, datetime.min.time()),
                    payload_json={"row_id": row.get("row_id"), "source": "w4"},
                ),
            )
        met.append((c, row))
    db.flush()
    routing.route_all(db, bundle)  # conference met => same routing recompute (tier, tag, bucket)
    for c, row in met:
        db.refresh(c)
        if c.tier == 3:
            ctx.propose(
                c,
                "draft",
                cfg.get("draft_voice", "elmar"),
                "W4: met at conference, existing Tier 3 contact: supervised reactivation draft",
                [{"rule": "W4", "row_id": row.get("row_id"), "tier": 3}],
                voice=cfg.get("draft_voice", "elmar"),
            )
            continue
        key = c.bucket_key or _fallback_key(c, cfg)
        if not c.bucket_key:
            c.bucket_key, c.tier = key, c.tier or cfg.get("fallback_tier", 2)
        ctx.propose(
            c,
            "enrol",
            key,
            "W4: conference lead, enrol (tag conference)",
            [{"rule": "W4", "row_id": row.get("row_id"), "tier": c.tier}],
        )
    for lead in uploaded:
        lead.extracted_json = {**(lead.extracted_json or {}), "w4_done": True}
    return ctx.summary({"rows": len(rows), "suppressed_rows": suppressed_rows})


def _fallback_key(c: Contact, cfg: dict) -> str:
    tier = c.tier or cfg.get("fallback_tier", 2)
    return "|".join(
        [
            c.deal_type or cfg.get("fallback_deal_type", "OTI"),
            f"T{tier}",
            cfg.get("fallback_stage", "Leads"),
            cfg.get("fallback_sender", "alexa"),
            cfg.get("fallback_platform", "apollo"),
            cfg.get("tag", "conference"),
        ]
    )


def _w5(db: Session, ctx: _Ctx, dataset_dir: str | Path, params: dict, bundle: Any = None) -> dict:
    cfg = {**ctx.cfg.get("w5", {}), **params}
    chatbot, routing, identity = _dep("chatbot"), _dep("routing"), _dep("identity")
    bundle = bundle or _bundle(dataset_dir)
    convs = (bundle.chatbot or {}).get("conversations", [])
    sessions: list[tuple[ChatSession, dict]] = []
    for conv in convs:
        sess = db.scalars(tq(ChatSession, ChatSession.external_id == str(conv.get("id")))).first()
        if sess is None:
            sess = chatbot.process_conversation(db, conv)
        sessions.append((sess, conv))
    db.flush()
    for sess, _ in sessions:
        if sess.contact_id is None and (sess.lead_json or {}).get("email"):
            email = identity.normalise_email(sess.lead_json["email"], bundle.domain_aliases)
            c = db.scalars(tq(Contact, Contact.email_norm == email, Contact.status != "merged")).first()
            if c is None:
                first, last = _split_name(sess.lead_json.get("name", ""))
                c = add(
                    db,
                    Contact(
                        email_norm=email,
                        first_name=first,
                        last_name=last,
                        status="active",
                        research_focus=sess.lead_json.get("research_area"),
                    ),
                )
                db.flush()
            identity.ensure_organisation(db, c, (sess.lead_json or {}).get("organisation"))
            sess.contact_id = c.id
    db.flush()
    routing.route_all(db, bundle)
    esc_kind = cfg.get("escalation_task_kind", "escalation")
    n_esc = n_follow = 0
    for sess, _conv in sessions:
        c = db.get(Contact, sess.contact_id) if sess.contact_id else None
        if c is None or ctx.is_suppressed(c):
            continue
        db.refresh(c)
        if sess.escalated:
            # B3a creates the escalation task at intake; adopt it into W5 (identity W5/c/task/escalation)
            pre = db.scalars(
                tq(
                    Action,
                    Action.contact_id == c.id,
                    Action.type == "task",
                    Action.key == esc_kind,
                    Action.workflow != ctx.workflow,
                )
            ).first()
            if pre is not None and (c.id, "task", esc_kind) not in ctx.existing:
                pre.workflow = ctx.workflow
                ctx.existing.add((c.id, "task", esc_kind))
                n_esc += 1
            elif ctx.propose(
                c,
                "task",
                esc_kind,
                "W5: chatbot escalation (quote / custom project / CDA)",
                [{"rule": "W5", "session": sess.id, "lead": sess.lead_json}],
            ):
                n_esc += 1
        if not sess.qualified:
            continue
        ev = [{"rule": "W5", "session": sess.id, "lead": sess.lead_json}]
        if ctx.propose(
            c, "task", cfg.get("followup_task_kind", "chatbot_followup"), "W5: qualified chatbot lead", ev
        ):
            n_follow += 1
        if c.tier == 3:
            ctx.propose(
                c,
                "draft",
                cfg.get("draft_voice", "elmar"),
                "W5: qualified chatbot lead on a Tier 3 contact: Elmar draft",
                ev,
                voice=cfg.get("draft_voice", "elmar"),
            )
        elif c.bucket_key and c.tier in ctx.tiers:
            ctx.propose(c, "enrol", c.bucket_key, "W5: qualified chatbot lead, enrol (tag chatbot_lead)", ev)
    return ctx.summary({"conversations": len(convs), "escalation_tasks": n_esc, "followup_tasks": n_follow})


def run_workflow(db: Session, name: str, dataset_dir: str | Path, params: dict | None = None) -> dict:
    """Run one workflow (W1..W5 or a spec alias). Flushes; the caller commits. Returns a summary dict."""
    cfg = config_store.get("workflows", db)
    wf = resolve_name(name, cfg)
    ctx = _Ctx(db, wf, cfg)
    params = params or {}
    bundle = params.pop("_bundle", None)
    if wf == "W1":
        out = _w1(db, ctx, params, dataset_dir, bundle)
    elif wf == "W2":
        out = _w2(db, ctx, params)
    elif wf == "W3":
        out = _w3(db, ctx, params)
    elif wf == "W4":
        out = _w4(db, ctx, dataset_dir, params, bundle)
    else:
        out = _w5(db, ctx, dataset_dir, params, bundle)
    db.flush()
    return out
