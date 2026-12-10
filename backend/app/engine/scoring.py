"""M3 scoring: bot rules B1-B4, ICP score (0-100), engagement score (raw and bot-adjusted)."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.engine.identity import load_config
from app.models import Contact, EngagementEvent, Organization
from app.tenancy import tq

# --------------------------------------------------------------------------- bots


def _ts(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", ""))
        except ValueError:
            return None
    return None


def _mark(ev: EngagementEvent, rule: str) -> None:
    if not ev.is_automated:
        ev.is_automated = True
        ev.automated_rule = rule


def flag_automated(events: list[EngagementEvent]) -> None:
    """Set `is_automated` / `automated_rule` (B1-B4) on open/click events. Automated events are kept."""
    cfg = load_config("bots")
    scan_ua = [s.lower() for s in cfg.get("scanner_user_agents", [])]
    scan_ip = tuple(cfg.get("scanner_ip_prefixes", []))
    b1 = float(cfg.get("b1_seconds", 10))
    min_links = int(cfg.get("b2_min_links", 3))
    window = float(cfg.get("b2_window_seconds", 60))
    b4_min = int(cfg.get("b4_min_recipients", 3))

    # AR: an out-of-office / automatic reply is not a substantive reply (kept, zero weight)
    auto_reply = [re.compile(x, re.I) for x in cfg.get("auto_reply_patterns", [])]
    for e in events:
        if e.type == "reply":
            body = str((e.payload_json or {}).get("body") or "")
            e.is_automated, e.automated_rule = False, None
            if body and any(rx.search(body) for rx in auto_reply):
                _mark(e, "AR")

    cand = [e for e in events if e.type in ("open", "click")]
    for e in cand:
        e.is_automated, e.automated_rule = False, None

    # B1: click within N seconds of delivery
    for e in cand:
        delivered = _ts((e.payload_json or {}).get("delivered_ts"))
        if e.type == "click" and delivered and 0 <= (e.ts - delivered).total_seconds() <= b1:
            _mark(e, "B1")
    # B2: >= N distinct links of one message to one recipient all clicked inside the window
    groups: dict[tuple, list[EngagementEvent]] = defaultdict(list)
    for e in cand:
        p = e.payload_json or {}
        if e.type == "click" and p.get("message_id") and p.get("link_id"):
            groups[(e.contact_id, p["message_id"])].append(e)
    for grp in groups.values():
        if len({g.payload_json["link_id"] for g in grp}) >= min_links:
            grp.sort(key=lambda g: g.ts)
            span = (grp[-1].ts - grp[0].ts).total_seconds()
            if span <= window:
                for g in grp:
                    _mark(g, "B2")
    # B3: scanner user agent or IP range
    for e in cand:
        p = e.payload_json or {}
        ua = str(p.get("user_agent") or "").lower()
        ip = str(p.get("ip") or "")
        if (ua and any(s in ua for s in scan_ua)) or (ip and ip.startswith(scan_ip)):
            _mark(e, "B3")
    # B4: opens, same message + organisation + same second, >= N distinct recipients, no later real activity
    last_real: dict[int | None, datetime] = {}
    for e in events:
        if e.type not in ("open", "delivered") and not e.is_automated:
            last_real[e.contact_id] = max(e.ts, last_real.get(e.contact_id, e.ts))
    opens: dict[tuple, list[EngagementEvent]] = defaultdict(list)
    for e in cand:
        p = e.payload_json or {}
        if e.type == "open" and not e.is_automated and p.get("message_id") and p.get("org_domain"):
            opens[(p["message_id"], p["org_domain"], e.ts.replace(microsecond=0))].append(e)
    for grp in opens.values():
        if len({g.contact_id for g in grp}) >= b4_min:
            for g in grp:
                if not (g.contact_id in last_real and last_real[g.contact_id] > g.ts):
                    _mark(g, "B4")


# --------------------------------------------------------------------------- ICP


def _best(pairs: list, text: str) -> float:
    best = 0.0
    for pattern, value in pairs:
        if re.search(pattern, text, re.I):
            best = max(best, float(value))
    return best


def _org_type(org: Organization | None, rules: list) -> str:
    if org is None:
        return "other"
    if org.type:
        return org.type
    text = f"{org.name} {org.domain}"
    for typ, pattern in rules:
        if re.search(pattern, text, re.I):
            return typ
    return "other"


def icp_breakdown(contact: Contact, org: Organization | None, cfg: dict) -> tuple[float, dict]:
    """ICP score 0-100 and the per-factor inputs that produced it."""
    icp = cfg["icp"]
    w = icp["weights"]
    total_w = sum(w.values()) or 1
    title = (contact.title or "").lower()
    text = f"{title} {(contact.research_focus or '').lower()}".strip()
    otype = _org_type(org, icp.get("org_type_rules", []))
    tclass, tval = icp.get("default_target_class", "other"), float(icp.get("default_target_value", 0.2))
    for pattern, cls, val in icp.get("target_class", []):
        if re.search(pattern, text, re.I):
            tclass, tval = cls, float(val)
            break
    factors = {
        "title": _best([(re.escape(k), v) for k, v in icp["title_keywords"]], title),
        "seniority": float(icp["seniority"].get(contact.seniority or "", icp.get("default_seniority", 0.3))),
        "org_type": float(icp["org_type"].get(otype, icp["org_type"].get("other", 0.3))),
        "research_focus": _best(icp["research_focus"], text),
        "target_class": tval,
        "relevance": _best(icp["relevance"], text),
    }
    score = sum(w.get(k, 0) * v for k, v in factors.items()) * 100 / total_w
    return round(score, 2), {"factors": factors, "org_type": otype, "target_class": tclass}


# --------------------------------------------------------------------------- engagement


def event_weight(ev: EngagementEvent, cfg: dict) -> float:
    e = cfg["engagement"]
    base = float(e["weights"].get(ev.type, 0))
    if ev.type == "attend":
        minutes = float((ev.payload_json or {}).get("minutes_attended") or 0)
        base += minutes / float(e.get("minutes_divisor", 10))
    return base


def decay(ts: datetime, as_of: date, half_life: float) -> float:
    age = max((as_of - ts.date()).days, 0)
    return 0.5 ** (age / half_life)


def engagement_scores(events: list[EngagementEvent], as_of: date, cfg: dict) -> tuple[float, float]:
    """(raw, adjusted). Raw counts automated events, adjusted ignores them."""
    half = float(cfg["engagement"]["half_life_days"])
    raw = adj = 0.0
    for ev in events:
        v = event_weight(ev, cfg) * decay(ev.ts, as_of, half)
        raw += v
        if not ev.is_automated:
            adj += v
    return round(raw, 4), round(adj, 4)


def score_all(db: Session, as_of: date) -> None:
    """Compute ICP and engagement scores for every contact (writes, no commit)."""
    cfg = load_config("scoring")
    by_contact: dict[int, list[EngagementEvent]] = defaultdict(list)
    for ev in db.scalars(tq(EngagementEvent, EngagementEvent.contact_id.is_not(None))):
        by_contact[ev.contact_id].append(ev)
    orgs = {o.id: o for o in db.scalars(tq(Organization))}
    for c in db.scalars(tq(Contact)):
        if c.status == "merged":
            continue
        org = orgs.get(c.org_id) if c.org_id else None
        c.icp_score, info = icp_breakdown(c, org, cfg)
        if not c.target_class:
            c.target_class = info["target_class"]
        if org is not None and not org.type:
            org.type = info["org_type"] if info["org_type"] != "other" else None
        c.engagement_raw, c.engagement_score = engagement_scores(by_contact.get(c.id, []), as_of, cfg)
    db.flush()
