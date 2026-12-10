"""Mock platform adapters: platform-shaped fixtures -> platform-neutral records (engine.types)."""

from __future__ import annotations

from pathlib import Path

from app.engine.adapters.base import MockAdapter, parse_ts, read_json
from app.engine.types import RawCampaign, RawEnrollment, RawEvent, RawRecord

INSTANTLY_EVENT_MAP = {
    "email_sent": "delivered",
    "email_opened": "open",
    "link_clicked": "click",
    "reply_received": "reply",
}
SES_EVENT_MAP = {
    "Delivery": "delivered",
    "Open": "open",
    "Click": "click",
    "Bounce": "bounce",
    "Complaint": "complaint",
}


class ApolloAdapter(MockAdapter):
    platform = "apollo"
    fixture = "apollo.json"

    def campaigns(self) -> list[RawCampaign]:
        return [
            RawCampaign(s["id"], "apollo", "sequence", s.get("name", ""), s.get("topic"), s.get("owner"))
            for s in self.fetch().get("sequences", [])
        ]

    def records(self) -> list[RawRecord]:
        return [
            RawRecord(
                "apollo",
                c["id"],
                c.get("email", ""),
                c.get("first_name", ""),
                c.get("last_name", ""),
                c.get("title"),
                c.get("organization_name"),
                c.get("organization_domain"),
                bool(c.get("unsubscribed")),
                {"sequence_ids": c.get("sequence_ids", [])},
            )
            for c in self.fetch().get("contacts", [])
        ]

    def events(self) -> list[RawEvent]:
        return [
            RawEvent(
                a["id"],
                "apollo",
                a["contact_id"],
                a["type"],
                parse_ts(a["ts"]),
                a.get("sequence_id"),
                a.get("message_id"),
                parse_ts(a.get("delivered_ts")),
                a.get("user_agent"),
                a.get("ip"),
                a.get("link_id"),
                payload={"body": a["body"]} if a.get("body") else {},
            )
            for a in self.fetch().get("activities", [])
        ]

    def enrollments(self) -> list[RawEnrollment]:
        return [
            RawEnrollment(
                "apollo", e["contact_id"], e["sequence_id"], e["status"], parse_ts(e.get("next_step_at"))
            )
            for e in self.fetch().get("enrollments", [])
        ]


class InstantlyAdapter(MockAdapter):
    platform = "instantly"
    fixture = "instantly.json"

    def campaigns(self) -> list[RawCampaign]:
        return [
            RawCampaign(c["id"], "instantly", "sequence", c.get("name", ""), c.get("topic"), c.get("owner"))
            for c in self.fetch().get("campaigns", [])
        ]

    def records(self) -> list[RawRecord]:
        return [
            RawRecord(
                "instantly",
                r["id"],
                r.get("email", ""),
                r.get("first_name", ""),
                r.get("last_name", ""),
                r.get("title"),
                r.get("company_name"),
                r.get("company_domain"),
                r.get("status") == "unsubscribed",
            )
            for r in self.fetch().get("leads", [])
        ]

    def events(self) -> list[RawEvent]:
        out = []
        for e in self.fetch().get("events", []):
            etype = INSTANTLY_EVENT_MAP.get(e["event_type"])
            if etype is None:
                continue
            out.append(
                RawEvent(
                    e["id"],
                    "instantly",
                    e["lead_id"],
                    etype,
                    parse_ts(e["timestamp"]),
                    e.get("campaign_id"),
                    e.get("message_id"),
                    parse_ts(e.get("delivered_at")),
                    e.get("user_agent"),
                    e.get("ip_address"),
                    e.get("link_id"),
                    payload={"body": e["body"]} if e.get("body") else {},
                )
            )
        return out

    def enrollments(self) -> list[RawEnrollment]:
        return [
            RawEnrollment(
                "instantly", e["lead_id"], e["campaign_id"], e["status"], parse_ts(e.get("next_step_at"))
            )
            for e in self.fetch().get("enrollments", [])
        ]


class SesAdapter(MockAdapter):
    platform = "ses"
    fixture = "ses.json"

    def campaigns(self) -> list[RawCampaign]:
        return [
            RawCampaign(x["id"], "ses", "blast", x.get("name", ""), x.get("topic"))
            for x in self.fetch().get("lists", [])
        ]

    def records(self) -> list[RawRecord]:
        return [
            RawRecord(
                "ses",
                s["id"],
                s.get("email", ""),
                s.get("first_name", ""),
                s.get("last_name", ""),
                s.get("title"),
                s.get("org_name"),
                s.get("org_domain"),
                s.get("status") == "UNSUBSCRIBED",
                {"list_id": s.get("list_id")},
            )
            for s in self.fetch().get("subscribers", [])
        ]

    def events(self) -> list[RawEvent]:
        domains = {s["id"]: s.get("org_domain") for s in self.fetch().get("subscribers", [])}
        out = []
        for e in self.fetch().get("events", []):
            etype = SES_EVENT_MAP.get(e["eventType"])
            if etype is None:
                continue
            mail = e.get("mail", {})
            block = (
                e.get(
                    {"open": "open", "click": "click", "bounce": "bounce", "complaint": "complaint"}.get(
                        etype, ""
                    ),
                    {},
                )
                or {}
            )
            ts = parse_ts(block.get("timestamp")) or parse_ts(mail.get("timestamp"))
            payload = {}
            if etype == "bounce":
                payload = {"bounceType": block.get("bounceType")}
            if etype == "click":
                payload = {"link": block.get("link")}
            out.append(
                RawEvent(
                    e["id"],
                    "ses",
                    e["subscriber_id"],
                    etype,
                    ts,
                    mail.get("campaign_id"),
                    mail.get("messageId"),
                    parse_ts(mail.get("delivered_ts")),
                    block.get("userAgent"),
                    block.get("ipAddress"),
                    block.get("linkId"),
                    domains.get(e["subscriber_id"]),
                    payload,
                )
            )
        return out


class ZoomAdapter(MockAdapter):
    platform = "zoom"
    fixture = "zoom.json"

    def _webinar(self) -> dict:
        return self.fetch().get("webinar") or {}

    def campaigns(self) -> list[RawCampaign]:
        w = self._webinar()
        if not w:
            return []
        return [RawCampaign(w.get("campaign_id") or w["id"], "zoom", "webinar", w.get("topic", ""), "OTI")]

    def records(self) -> list[RawRecord]:
        return [
            RawRecord(
                "zoom",
                r["id"],
                r.get("email", ""),
                r.get("first_name", ""),
                r.get("last_name", ""),
                r.get("job_title"),
                r.get("org"),
                r.get("org_domain"),
                False,
                {"status": r.get("status")},
            )
            for r in self.fetch().get("registrants", [])
        ]

    def events(self) -> list[RawEvent]:
        data, w = self.fetch(), self._webinar()
        cid = w.get("campaign_id") or w.get("id")
        start = parse_ts(w.get("start_time"))
        regs = data.get("registrants", [])
        by_email = {r["email"].lower(): r["id"] for r in regs}
        out: list[RawEvent] = []
        attended: set[str] = set()
        for r in regs:
            out.append(
                RawEvent(
                    f"{r['id']}:register",
                    "zoom",
                    r["id"],
                    "register",
                    parse_ts(r.get("registered_at")) or start,
                    cid,
                    org_domain=r.get("org_domain"),
                )
            )
        for p in data.get("participants", []):
            rid = p.get("registrant_id") or by_email.get(p.get("email", "").lower())
            if rid is None:
                continue
            attended.add(rid)
            out.append(
                RawEvent(
                    f"{rid}:attend",
                    "zoom",
                    rid,
                    "attend",
                    parse_ts(p.get("join_time")) or start,
                    cid,
                    payload={"minutes_attended": p.get("duration_min", 0)},
                )
            )
        for r in regs:
            if r["id"] not in attended:
                out.append(RawEvent(f"{r['id']}:no_show", "zoom", r["id"], "no_show", start, cid))
        for i, q in enumerate(data.get("qa", [])):
            rid = q.get("registrant_id") or by_email.get(q.get("email", "").lower())
            if rid is None:
                continue
            out.append(
                RawEvent(
                    f"{rid}:qa:{i}",
                    "zoom",
                    rid,
                    "qa",
                    parse_ts(q.get("time")) or start,
                    cid,
                    payload={"question": q.get("question", "")},
                )
            )
        return out


class OutlookAdapter(MockAdapter):
    platform = "outlook"

    def threads_raw(self) -> list[dict]:
        if self.dataset_dir is None:
            return []
        tdir = self.dataset_dir / "threads"
        return [read_json(p) for p in sorted(tdir.glob("*.json"))] if tdir.exists() else []

    def fetch(self) -> dict:
        return {"threads": self.threads_raw()}


class LinkedInAdapter(MockAdapter):
    """Tasks only (no automation): `create_task` writes an Elmar task to the outbox."""

    platform = "linkedin"

    def create_task(
        self,
        contact_ref,
        kind: str = "linkedin",
        note: str = "",
        *,
        db=None,
        sender_key: str | None = None,
        tier: int | None = None,
    ) -> dict:
        return self._guarded(
            "linkedin_task",
            contact_ref,
            {"kind": kind, "note": note},
            db=db,
            sender_key=sender_key or "elmar",
            tier=tier,
        )


class ConferenceIntake(MockAdapter):
    platform = "conference"
    fixture = "conference.json"

    def _event(self) -> dict:
        return self.fetch().get("event") or {}

    def campaigns(self) -> list[RawCampaign]:
        ev = self._event()
        if not ev:
            return []
        return [
            RawCampaign(
                ev.get("campaign_id") or ev["id"], "conference", "conference", ev.get("name", ""), "OTI"
            )
        ]

    def records(self) -> list[RawRecord]:
        out = []
        for r in self.fetch().get("csv_rows", []):
            name = (r.get("name") or "").strip()
            first, _, last = name.partition(" ")
            out.append(
                RawRecord(
                    "conference",
                    r["row_id"],
                    r.get("email", ""),
                    first,
                    last.strip(),
                    None,
                    r.get("affiliation"),
                    None,
                    False,
                    {"research_topic": r.get("research_topic"), "kind": r.get("kind")},
                )
            )
        return out

    def events(self) -> list[RawEvent]:
        ev = self._event()
        cid = ev.get("campaign_id") or ev.get("id", "conf_1")
        ts = parse_ts(ev.get("date"))
        return [
            RawEvent(f"{r['row_id']}:attend", "conference", r["row_id"], "attend", ts, cid)
            for r in self.fetch().get("csv_rows", [])
            if ts is not None
        ]


class ChatbotIntake(MockAdapter):
    """Conversations only; the chatbot module extracts leads later."""

    platform = "chatbot"
    fixture = "chatbot.json"


ADAPTERS = {
    "apollo": ApolloAdapter,
    "instantly": InstantlyAdapter,
    "ses": SesAdapter,
    "zoom": ZoomAdapter,
    "outlook": OutlookAdapter,
    "linkedin": LinkedInAdapter,
    "conference": ConferenceIntake,
    "chatbot": ChatbotIntake,
}


def get_adapter(platform: str, dataset_dir: str | Path | None = None, db=None) -> MockAdapter:
    """Mock adapter for `platform` (swap for the live class with the same method names later)."""
    try:
        return ADAPTERS[platform](dataset_dir, db)
    except KeyError:
        raise ValueError(f"unknown platform: {platform}") from None
