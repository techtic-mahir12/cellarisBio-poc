"""Read-only domain check (SPF, DKIM, DMARC, MX) and mock send metrics that pause unhealthy senders (G5).

The default resolver answers from the fixture table in `config/domains.yaml` (the POC domains are fictional
`.example` names). `mode: live` switches to dnspython against real DNS. A resolver is any callable
`resolver(name, rtype) -> list[str]` (empty list = no record).
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from sqlalchemy.orm import Session

from app import audit, config_store
from app.clock import utcnow
from app.models import DomainCheck, Enrollment, Sender
from app.tenancy import add, tq

logger = logging.getLogger(__name__)

Resolver = Callable[[str, str], list[str]]


def fixture_resolver(domains_cfg: dict, dkim_selector: str) -> Resolver:
    """Build a resolver over the `domains:` fixture table."""
    table = domains_cfg or {}

    def resolve(name: str, rtype: str) -> list[str]:
        name = name.lower().rstrip(".")
        for domain, spec in table.items():
            dns = (spec or {}).get("dns", {})
            if name == domain and rtype == "MX":
                return list(dns.get("mx", []))
            if name == domain and rtype == "TXT":
                return [dns["spf"]] if dns.get("spf") else []
            if name == f"_dmarc.{domain}" and rtype == "TXT":
                return [dns["dmarc"]] if dns.get("dmarc") else []
            if name == f"{dkim_selector}._domainkey.{domain}" and rtype == "TXT":
                return [dns["dkim"]] if dns.get("dkim") else []
        return []

    return resolve


def live_resolver() -> Resolver:
    import dns.resolver

    res = dns.resolver.Resolver()
    res.lifetime = 5.0

    def resolve(name: str, rtype: str) -> list[str]:
        try:
            answers = res.resolve(name, rtype)
        except Exception:
            return []
        out = []
        for rdata in answers:
            if rtype == "TXT":
                out.append(b"".join(rdata.strings).decode("utf-8", "replace"))
            else:
                out.append(rdata.to_text())
        return out

    return resolve


def default_resolver(cfg: dict | None = None) -> Resolver:
    cfg = cfg if cfg is not None else config_store.get("domains")
    if cfg.get("mode", "fixture") == "live":
        return live_resolver()
    return fixture_resolver(cfg.get("domains", {}), cfg.get("dkim_selector", "default"))


def check_domain(domain: str, resolver: Resolver | None = None, db: Session | None = None) -> dict:
    """SPF/DKIM/DMARC/MX pass/fail for one domain, with the records found."""
    cfg = config_store.get("domains", db)
    resolve = resolver or default_resolver(cfg)
    selector = cfg.get("dkim_selector", "default")
    domain = domain.lower().strip()

    def txt(name: str, prefix: str) -> list[str]:
        return [r for r in resolve(name, "TXT") if r.lower().startswith(prefix)]

    spf = txt(domain, "v=spf1")
    dkim = txt(f"{selector}._domainkey.{domain}", "v=dkim1")
    dmarc = txt(f"_dmarc.{domain}", "v=dmarc1")
    mx = resolve(domain, "MX")

    def verdict(records: list[str]) -> str:
        return "pass" if records else "fail"

    return {
        "domain": domain,
        "spf": verdict(spf),
        "dkim": verdict(dkim),
        "dmarc": verdict(dmarc),
        "mx": verdict(mx),
        "records": {"spf": spf, "dkim": dkim, "dmarc": dmarc, "mx": mx},
        "dkim_selector": selector,
    }


def _thresholds(db: Session | None = None) -> dict:
    sender_cfg = config_store.get("senders", db)
    dom_cfg = config_store.get("domains", db)
    return {**dom_cfg.get("default_thresholds", {}), **sender_cfg.get("thresholds", {})}


def _sender_domains(db: Session) -> dict[str, list[str]]:
    """sender key -> its sending domains (Sender rows first, then config/senders.yaml, then domains.yaml)."""
    out: dict[str, list[str]] = {}
    for s in db.scalars(tq(Sender)).all():
        out[s.key] = list(s.domains or [s.domain])
    for s in config_store.get("senders").get("senders", []):
        out.setdefault(s["key"], list(s.get("domains", [])))
    for domain, spec in config_store.get("domains").get("domains", {}).items():
        key = (spec or {}).get("sender")
        if key and domain not in out.get(key, []) and key not in out:
            out.setdefault(key, []).append(domain)
    return out


def domain_metrics(domain: str, db: Session | None = None) -> dict:
    spec = config_store.get("domains", db).get("domains", {}).get(domain) or {}
    return dict(spec.get("metrics", {}))


def domain_is_unhealthy(metrics: dict, thresholds: dict) -> bool:
    if not metrics:
        return False
    return metrics.get("bounce_rate", 0) > thresholds.get("bounce_rate", 1) or metrics.get(
        "complaint_rate", 0
    ) > thresholds.get("complaint_rate", 1)


def check_senders(db: Session) -> list[dict]:
    """Check every sending domain: DNS verdicts, mock metrics, health. Stores a DomainCheck row per domain."""
    thresholds = _thresholds(db)
    rows: list[dict] = []
    for sender_key, domains in _sender_domains(db).items():
        for domain in domains:
            res = check_domain(domain, db=db)
            metrics = domain_metrics(domain, db)
            unhealthy = domain_is_unhealthy(metrics, thresholds)
            row = db.scalars(tq(DomainCheck, DomainCheck.domain == domain)).first()
            if row is None:
                row = add(db, DomainCheck(domain=domain))
            row.spf, row.dkim, row.dmarc, row.mx = res["spf"], res["dkim"], res["dmarc"], res["mx"]
            row.checked_at = utcnow()
            rows.append(
                {
                    **res,
                    "sender": sender_key,
                    "metrics": metrics,
                    "thresholds": thresholds,
                    "healthy": not unhealthy,
                    "problem": _problem(metrics, thresholds) if unhealthy else None,
                }
            )
    db.flush()
    return rows


def _problem(metrics: dict, thresholds: dict) -> str:
    parts = []
    if metrics.get("bounce_rate", 0) > thresholds.get("bounce_rate", 1):
        parts.append(f"bounce rate {metrics['bounce_rate']:.1%} > {thresholds['bounce_rate']:.1%}")
    if metrics.get("complaint_rate", 0) > thresholds.get("complaint_rate", 1):
        parts.append(f"complaint rate {metrics['complaint_rate']:.2%} > {thresholds['complaint_rate']:.2%}")
    return "; ".join(parts)


def apply_health(db: Session) -> None:
    """Pause (mark unhealthy) every sender with a domain over the thresholds; restore it when back under.

    Active enrolments of an unhealthy sender's platform stay as they are; the G5 guard blocks sends.
    """
    rows = check_senders(db)
    by_sender: dict[str, list[dict]] = {}
    for r in rows:
        by_sender.setdefault(r["sender"], []).append(r)
    for sender in db.scalars(tq(Sender)).all():
        rows_of = by_sender.get(sender.key, [])
        bad = [r for r in rows_of if not r["healthy"]]
        # One bad sister domain does not stop the sender: it is "degraded" and sends go out on the healthy ones.
        new_status = "healthy" if not bad else "degraded" if len(bad) < len(rows_of) else "unhealthy"
        sender.unhealthy_domains = [r["domain"] for r in bad]
        if sender.health_status != new_status:
            audit.log(
                db,
                "system",
                "sender",
                sender.key,
                "sender_unhealthy" if bad else "sender_recovered",
                {
                    "domains": [r["domain"] for r in bad],
                    "problems": [r["problem"] for r in bad],
                    "status": new_status,
                    "guard": "G5" if bad else None,
                },
            )
            sender.health_status = new_status
    db.flush()


def sender_health(db: Session) -> dict:
    """The data behind `GET /senders/health` and the MCP `sender_health` tool."""
    rows = check_senders(db)
    by_sender: dict[str, list[dict]] = {}
    for r in rows:
        by_sender.setdefault(r["sender"], []).append(r)
    senders = []
    for s in db.scalars(tq(Sender).order_by(Sender.id)).all():
        active = db.scalars(
            tq(Enrollment, Enrollment.platform == s.channel, Enrollment.status == "active")
        ).all()
        senders.append(
            {
                "key": s.key,
                "name": s.name,
                "channel": s.channel,
                "daily_cap": s.daily_cap,
                "health_status": s.health_status,
                "paused": s.health_status == "unhealthy",
                "active_enrolments": len(active),
                "domains": by_sender.get(s.key, []),
            }
        )
    return {
        "thresholds": _thresholds(),
        "mode": config_store.get("domains").get("mode", "fixture"),
        "all_healthy": all(s["health_status"] == "healthy" for s in senders),
        "senders": senders,
    }
