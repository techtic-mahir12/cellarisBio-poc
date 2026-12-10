"""Domain check: SPF/DKIM/DMARC/MX through an injectable resolver, and mock metrics that pause a sender."""

from __future__ import annotations

from app import config_store
from app.engine import cycle, domain_check
from app.models import AuditLog, DomainCheck, Sender
from app.tenancy import tq

UNHEALTHY = "cellarisbio-labs.example"


def test_check_domain_fixture_pass():
    res = domain_check.check_domain("cellarisbio.example")
    assert (res["spf"], res["dkim"], res["dmarc"], res["mx"]) == ("pass",) * 4
    assert res["records"]["mx"] == ["10 mail.cellarisbio.example"]


def test_check_domain_missing_records_fail():
    res = domain_check.check_domain("cellarisbio-bio.example")  # fixture has no DMARC
    assert res["dmarc"] == "fail" and res["spf"] == "pass"
    unknown = domain_check.check_domain("nowhere.example")
    assert {unknown[k] for k in ("spf", "dkim", "dmarc", "mx")} == {"fail"}


def test_check_domain_injected_resolver_and_selector():
    seen = []

    def resolver(name: str, rtype: str) -> list[str]:
        seen.append((name, rtype))
        if name.startswith("_dmarc."):
            return ["v=DMARC1; p=reject"]
        if "_domainkey" in name:
            return ["v=DKIM1; k=rsa; p=abc"]
        return ["10 mx.test.example"] if rtype == "MX" else ["v=spf1 -all"]

    res = domain_check.check_domain("test.example", resolver)
    assert (res["spf"], res["dkim"], res["dmarc"], res["mx"]) == ("pass",) * 4
    selector = config_store.get("domains")["dkim_selector"]
    assert (f"{selector}._domainkey.test.example", "TXT") in seen


def test_live_mode_uses_dns_resolver(monkeypatch):
    monkeypatch.setattr(config_store, "get", lambda name, db=None: {"mode": "live", "dkim_selector": "s"})
    called = {}
    monkeypatch.setattr(domain_check, "live_resolver", lambda: called.setdefault("r", lambda n, t: []))
    assert domain_check.check_domain("real.example")["spf"] == "fail"
    assert "r" in called


def test_one_bad_domain_degrades_its_sender_and_blocks_only_that_domain(db):
    cycle.persist_senders(db)
    rows = domain_check.check_senders(db)
    assert [r["domain"] for r in rows if not r["healthy"]] == [UNHEALTHY]
    assert db.query(DomainCheck).count() == len(rows)
    domain_check.apply_health(db)
    status = {s.key: s.health_status for s in db.scalars(tq(Sender))}
    assert status == {"elmar": "healthy", "alexa": "degraded", "amanda": "healthy"}
    alexa_row = db.scalars(tq(Sender, Sender.key == "alexa")).one()
    assert alexa_row.unhealthy_domains == [UNHEALTHY]
    ev = db.scalars(tq(AuditLog, AuditLog.event == "sender_unhealthy")).one()
    assert ev.entity_id == "alexa" and ev.detail_json["guard"] == "G5"
    domain_check.apply_health(db)  # idempotent: no second audit row
    assert db.query(AuditLog).filter(AuditLog.event == "sender_unhealthy").count() == 1


def test_sender_health_shape(db):
    cycle.persist_senders(db)
    domain_check.apply_health(db)
    out = domain_check.sender_health(db)
    assert out["all_healthy"] is False and out["thresholds"]["bounce_rate"] == 0.05
    alexa = next(s for s in out["senders"] if s["key"] == "alexa")
    assert {d["domain"] for d in alexa["domains"]} == {"cellaris-sci.example", UNHEALTHY}
