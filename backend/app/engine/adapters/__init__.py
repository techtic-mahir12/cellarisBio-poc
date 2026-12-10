"""Adapters: `load_bundle(dataset_dir)` reads a dataset; platform classes + `get_adapter` for outbound."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from app.engine.adapters.base import MockAdapter, parse_ts, read_json
from app.engine.adapters.platforms import (
    ADAPTERS,
    ApolloAdapter,
    ChatbotIntake,
    ConferenceIntake,
    InstantlyAdapter,
    LinkedInAdapter,
    OutlookAdapter,
    SesAdapter,
    ZoomAdapter,
    get_adapter,
)
from app.engine.types import Bundle, RawMessage, RawThread

__all__ = [
    "ADAPTERS",
    "ApolloAdapter",
    "ChatbotIntake",
    "ConferenceIntake",
    "InstantlyAdapter",
    "LinkedInAdapter",
    "MockAdapter",
    "OutlookAdapter",
    "SesAdapter",
    "ZoomAdapter",
    "get_adapter",
    "load_bundle",
]


def _threads(dataset_dir: Path) -> list[RawThread]:
    out = []
    for t in OutlookAdapter(dataset_dir).threads_raw():
        msgs = [
            RawMessage(
                m["id"],
                m.get("thread_id", t["thread_id"]),
                m.get("from", ""),
                m.get("to", ""),
                parse_ts(m["sent_at"]),
                m["direction"],
                m.get("subject", ""),
                m.get("body", ""),
                bool(m.get("automated")),
            )
            for m in t.get("messages", [])
        ]
        out.append(RawThread(t["thread_id"], t.get("contact_email", ""), t.get("subject", ""), msgs))
    return out


def load_bundle(dataset_dir: str | Path) -> Bundle:
    """Read `fixtures/*.json`, `threads/*.json` and `meta.json`; missing files give empty lists."""
    d = Path(dataset_dir)
    meta = read_json(d / "meta.json")
    as_of = date.fromisoformat(meta["as_of"]) if meta.get("as_of") else date.today()
    bundle = Bundle(as_of=as_of, dataset_dir=str(d))
    for cls in (ApolloAdapter, InstantlyAdapter, SesAdapter, ZoomAdapter, ConferenceIntake):
        a = cls(d)
        bundle.campaigns += a.campaigns()
        bundle.records += a.records()
        bundle.events += a.events()
        bundle.enrollments += a.enrollments()
    bundle.threads = _threads(d)
    bundle.domain_aliases = read_json(d / "fixtures" / "reference.json").get("domain_aliases", {})
    raw_enrichment = read_json(d / "fixtures" / "enrichment.json").get("by_email", {})
    if isinstance(raw_enrichment, list):  # the supplied external dataset stores [[email, row], ...]
        raw_enrichment = {k: v for k, v in raw_enrichment}
    bundle.enrichment = {str(k).lower(): v for k, v in raw_enrichment.items()}
    bundle.webinar = ZoomAdapter(d).fetch().get("webinar") or None
    conf = ConferenceIntake(d).fetch()
    bundle.conference = conf or None
    chat = ChatbotIntake(d).fetch()
    bundle.chatbot = chat or None
    return bundle
