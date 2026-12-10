"""`run_cycle`: one synchronous pass, plain Python (no web code), so a scheduler can call it unchanged.

load bundle -> campaigns + senders -> identity + suppression -> events -> enrolments -> scoring ->
stage -> chatbot intake -> routing -> proposals -> domain health -> commit.
Dependencies on the other engine modules are resolved lazily through `_dep` (tests may monkeypatch it).
"""

from __future__ import annotations

import importlib
import time
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app import audit, config_store, llm
from app.clock import utcnow
from app.engine import domain_check
from app.engine.types import Bundle
from app.models import (
    Campaign,
    Contact,
    ContactSource,
    EngagementEvent,
    Enrollment,
    Sender,
    SequenceBucket,
)
from app.tenancy import add, tq

NON_ENGAGEMENT = {"bounce", "complaint", "unsubscribe"}
ENROLMENT_STATUS = {"active": "active", "paused": "paused", "completed": "done", "done": "done"}


def _dep(name: str) -> Any:
    """Import `app.engine.<name>` (or `app.engine.adapters` for 'adapters') lazily."""
    return importlib.import_module(f"app.engine.{name}")


def _llm_mode() -> str:
    fn = getattr(llm, "mode", None)
    return (
        fn()
        if callable(fn)
        else ("openai" if getattr(llm.settings, "openai_api_key", "") else "offline")
    )


class _Timer:
    def __init__(self) -> None:
        self.t: dict[str, float] = {}

    def run(self, phase: str, fn, *args, **kwargs):
        start = time.perf_counter()
        try:
            return fn(*args, **kwargs)
        finally:
            self.t[phase] = round(time.perf_counter() - start, 3)


def persist_campaigns(db: Session, bundle: Bundle) -> dict[tuple[str, str], int]:
    existing = {(c.platform, c.external_id): c for c in db.scalars(tq(Campaign)).all()}
    for rc in bundle.campaigns:
        row = existing.get((rc.platform, rc.external_id))
        if row is None:
            row = add(
                db,
                Campaign(
                    external_id=rc.external_id,
                    platform=rc.platform,
                    kind=rc.kind,
                    name=rc.name,
                    topic=rc.topic,
                ),
            )
            existing[(rc.platform, rc.external_id)] = row
        else:
            row.kind, row.name, row.topic = rc.kind, rc.name, rc.topic
    db.flush()
    return {k: v.id for k, v in existing.items()}


def apply_dataset_senders(db: Session, dataset_dir: str | Path | None) -> int:
    """Use the dataset's own sending domains and 30-day metrics (fixtures/sender_metrics.json) when it has them.

    They go in as tenant config over config/senders.yaml and config/domains.yaml, replaced on every cycle."""
    import json

    from app.models import TenantConfig

    path = Path(dataset_dir) / "fixtures" / "sender_metrics.json" if dataset_dir else None
    if path is None or not path.exists():
        return 0
    rows = json.loads(path.read_text()).get("domains", [])
    base = {s["key"]: s for s in config_store.get("senders").get("senders", [])}
    senders: dict[str, dict] = {}
    domains: dict[str, dict] = {}
    for r in rows:
        key = str(r["sender"]).lower()
        b = base.get(key, {})
        sd = senders.setdefault(
            key,
            {
                "key": key,
                "name": b.get("name") or key.capitalize(),
                "channel": r.get("channel") or b.get("channel", ""),
                "daily_cap": r.get("daily_cap") or b.get("daily_cap", 100),
                "domains": [],
            },
        )
        sd["domains"].append(r["domain"])
        spec: dict = {
            "sender": key,
            "metrics": {k: r[k] for k in ("sent_30d", "bounce_rate", "complaint_rate") if k in r},
        }
        if r.get("dns"):
            spec["dns"] = r["dns"]
        domains[r["domain"]] = spec
    for row in db.scalars(tq(TenantConfig, TenantConfig.name.in_(("senders", "domains")))).all():
        if (row.value_json or {}).get("_source") == "dataset":
            db.delete(row)
    db.flush()
    add(db, TenantConfig(name="senders", value_json={"_source": "dataset", "senders": list(senders.values())}))
    add(db, TenantConfig(name="domains", value_json={"_source": "dataset", "domains": domains}))
    db.flush()
    return len(senders)


def persist_senders(db: Session) -> int:
    existing = {s.key: s for s in db.scalars(tq(Sender)).all()}
    for s in config_store.get("senders", db).get("senders", []):
        domains = list(s.get("domains", []))
        row = existing.get(s["key"])
        if row is None:
            add(
                db,
                Sender(
                    key=s["key"],
                    name=s.get("name", s["key"]),
                    domain=domains[0] if domains else "",
                    domains=domains,
                    channel=s.get("channel", ""),
                    daily_cap=s.get("daily_cap", 100),
                ),
            )
        else:
            row.name, row.domains, row.channel = (
                s.get("name", row.name),
                domains,
                s.get("channel", row.channel),
            )
            row.domain = domains[0] if domains else row.domain
            row.daily_cap = s.get("daily_cap", row.daily_cap)
    db.flush()
    return len(config_store.get("senders", db).get("senders", []))


def persist_events(
    db: Session, bundle: Bundle, contact_by_source: dict, campaign_ids: dict
) -> list[EngagementEvent]:
    seen = {(p, e) for p, e in db.query(EngagementEvent.platform, EngagementEvent.external_id).all()}
    rows: list[EngagementEvent] = []
    for ev in bundle.events:
        if ev.type in NON_ENGAGEMENT or (ev.platform, ev.external_id) in seen:
            continue
        payload = {
            "message_id": ev.message_id,
            "delivered_ts": ev.delivered_ts.isoformat() if ev.delivered_ts else None,
            "user_agent": ev.user_agent,
            "ip": ev.ip,
            "link_id": ev.link_id,
            "org_domain": ev.org_domain,
            "record_external_id": ev.record_external_id,
            **(ev.payload or {}),
        }
        row = EngagementEvent(
            contact_id=contact_by_source.get((ev.platform, ev.record_external_id)),
            campaign_id=campaign_ids.get((ev.platform, ev.campaign_external_id))
            if ev.campaign_external_id
            else None,
            external_id=ev.external_id,
            platform=ev.platform,
            type=ev.type,
            ts=ev.ts,
            payload_json=payload,
        )
        rows.append(add(db, row))
        seen.add((ev.platform, ev.external_id))
    db.flush()
    return rows


def persist_enrollments(db: Session, bundle: Bundle, contact_by_source: dict) -> int:
    topics = {(c.platform, c.external_id): c for c in bundle.campaigns}
    buckets = {b.key: b for b in db.scalars(tq(SequenceBucket)).all()}
    seen = {(e.contact_id, e.platform, e.external_ref) for e in db.scalars(tq(Enrollment)).all()}
    created = 0
    for en in bundle.enrollments:
        cid = contact_by_source.get((en.platform, en.record_external_id))
        if cid is None or (cid, en.platform, en.campaign_external_id) in seen:
            continue
        camp = topics.get((en.platform, en.campaign_external_id))
        key = f"campaign|{en.platform}|{en.campaign_external_id}"
        bucket = buckets.get(key)
        if bucket is None:
            bucket = add(
                db,
                SequenceBucket(
                    key=key,
                    deal_type=(camp.topic if camp and camp.topic else "OTI"),
                    tier=1,
                    stage="Leads",
                    sender_id=(camp.owner if camp and camp.owner else ""),
                    platform=en.platform,
                    tag="intro",
                ),
            )
            db.flush()
            buckets[key] = bucket
        add(
            db,
            Enrollment(
                contact_id=cid,
                bucket_id=bucket.id,
                platform=en.platform,
                external_ref=en.campaign_external_id,
                status=ENROLMENT_STATUS.get(en.status, "active"),
                next_step_at=en.next_step_at,
            ),
        )
        seen.add((cid, en.platform, en.campaign_external_id))
        created += 1
    db.flush()
    return created


def draft_supervised(db: Session, proposed: list) -> int:
    """Write the Elmar-voice draft body for every proposed Tier 3 `draft` action (M6; stays a draft)."""
    from app.models import Deal, Draft

    n = 0
    todo = []
    for a in proposed:
        if a.type != "draft" or db.query(Draft).filter(Draft.action_id == a.id).first():
            continue
        deal = db.query(Deal).filter(Deal.contact_id == a.contact_id).order_by(Deal.id.desc()).first()
        todo.append((a, deal))
    try:  # one parallel round of LLM requests; the loop below then finds the replies ready
        _dep("drafting").prefetch_drafts(
            db,
            [(a.contact_id, d.id if d else None, a.key or "elmar",
              {"workflow": "cycle", "evidence": a.evidence_json or []}) for a, d in todo],
        )
    except Exception:  # noqa: BLE001 - optimisation only
        pass
    for a, deal in todo:
        try:
            _dep("drafting").draft_for(db, a.contact_id, deal.id if deal else None, a.key or "elmar",
                               {"workflow": "cycle", "evidence": a.evidence_json or []}, action_id=a.id)
            n += 1
        except Exception as exc:  # noqa: BLE001 - the action stands; reviewer sees no draft yet
            a.payload_json = {**(a.payload_json or {}), "draft_error": str(exc)}
    getattr(llm, "clear_prefetch", lambda: None)()
    return n


def chatbot_intake(db: Session, bundle: Bundle) -> int:
    # The chatbot answers from approved knowledge only: load it (idempotent) before any chat runs.
    if bundle.dataset_dir and (Path(bundle.dataset_dir) / "kb" / "knowledge.json").exists():
        _dep("retrieval").load_knowledge(db, bundle.dataset_dir)
    convs = (bundle.chatbot or {}).get("conversations", [])
    if not convs:
        return 0
    chatbot = _dep("chatbot")
    n = 0
    for conv in convs:
        chatbot.process_conversation(db, conv)
        n += 1
    db.flush()
    return n


def run_cycle(db: Session, dataset_dir: str | Path, trigger: str = "button") -> dict:
    """Run the whole pipeline on the dataset and commit. Returns counts, per-phase timings and llm_mode."""
    t0 = time.perf_counter()
    tm = _Timer()
    identity, suppression, scoring = _dep("identity"), _dep("suppression"), _dep("scoring")
    stage, routing = _dep("stage"), _dep("routing")
    adapters = _dep("adapters")

    bundle: Bundle = tm.run("load_bundle", adapters.load_bundle, dataset_dir)
    campaign_ids = tm.run("campaigns", persist_campaigns, db, bundle)
    apply_dataset_senders(db, bundle.dataset_dir)
    n_senders = persist_senders(db)
    tm.run("health", domain_check.apply_health, db)

    ident = tm.run("identity", identity.resolve, db, bundle.records, bundle.domain_aliases)
    db.flush()
    n_suppressed = tm.run(
        "suppression", suppression.apply, db, bundle.records, bundle.events, ident.contact_by_source
    )
    db.flush()
    events = tm.run("events", persist_events, db, bundle, ident.contact_by_source, campaign_ids)
    scoring.flag_automated(events)
    db.flush()
    n_enrol = tm.run("enrollments", persist_enrollments, db, bundle, ident.contact_by_source)
    enrich_report = tm.run("enrichment", _dep("enrichment").apply, db, bundle.enrichment)
    tm.run("scoring", scoring.score_all, db, bundle.as_of)
    report = tm.run("stage", stage.process_threads, db, bundle.threads, bundle.as_of)
    n_chat = tm.run("chatbot", chatbot_intake, db, bundle)
    routing_report = tm.run("routing", routing.route_all, db, bundle)
    proposed = tm.run("propose", routing.propose_actions, db, bundle.as_of)
    tm.run("drafts", draft_supervised, db, proposed)
    tm.run("health_final", domain_check.apply_health, db)

    counts = {
        "records": len(bundle.records),
        "events_in_bundle": len(bundle.events),
        "events_stored": len(events),
        "automated_events": sum(1 for e in events if e.is_automated),
        "campaigns": len(campaign_ids),
        "senders": n_senders,
        "contacts": db.query(Contact).filter(Contact.status != "merged").count(),
        "contact_sources": db.query(ContactSource).count(),
        "merges": getattr(ident, "merges", 0),
        "review_pairs": getattr(ident, "review_pairs", 0),
        "suppressed_by_rules": n_suppressed if isinstance(n_suppressed, int) else 0,
        "enrollments_persisted": n_enrol,
        "threads": len(bundle.threads),
        "chat_conversations": n_chat,
        "actions_proposed": len(proposed or []),
    }
    result = {
        "trigger": trigger,
        "as_of": bundle.as_of.isoformat(),
        "dataset_dir": str(dataset_dir),
        "llm_mode": _llm_mode(),
        "counts": counts,
        "timings": tm.t,
        "enrichment": _plain(enrich_report),
        "stage_report": _plain(report),
        "routing_report": _plain(routing_report),
        "total_seconds": round(time.perf_counter() - t0, 3),
        "finished_at": utcnow().isoformat(timespec="seconds"),
    }
    audit.log(
        db, "system", "cycle", None, "cycle", {"trigger": trigger, **counts, "llm_mode": result["llm_mode"]}
    )
    db.commit()
    return result


def _plain(obj: Any) -> Any:
    """Make a report object JSON-friendly (dataclass, dict or anything else)."""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, dict):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [_plain(v) for v in obj][:50]
    if hasattr(obj, "__dataclass_fields__"):
        return {k: _plain(getattr(obj, k)) for k in obj.__dataclass_fields__}
    return str(obj)
