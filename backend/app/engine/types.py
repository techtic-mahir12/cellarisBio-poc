"""Platform-neutral records. Adapters produce these; the engine consumes them. No web code, no ORM here."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

# Event types an adapter may emit. delivered/bounce/complaint/unsubscribe are not engagement:
#  - delivered is kept for campaign delivery metrics (stored as EngagementEvent type "delivered")
#  - bounce / complaint / unsubscribe drive suppression (U1-U3) and are never stored as engagement
EVENT_TYPES = (
    "delivered", "open", "click", "reply", "register", "attend", "no_show", "qa", "chat",
    "bounce", "complaint", "unsubscribe",
)


@dataclass
class RawCampaign:
    external_id: str
    platform: str
    kind: str  # sequence | blast | webinar | conference | chatbot
    name: str
    topic: str | None = None
    owner: str | None = None  # sender key


@dataclass
class RawRecord:
    """One person as one platform knows them."""

    platform: str  # apollo | instantly | ses | zoom | conference | chatbot | outlook
    external_id: str
    email: str  # as the platform holds it (not normalised)
    first_name: str = ""
    last_name: str = ""
    title: str | None = None
    org_name: str | None = None
    org_domain: str | None = None
    unsubscribed: bool = False  # opted out on that platform (U1)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class RawEvent:
    external_id: str  # the platform's event id
    platform: str
    record_external_id: str  # RawRecord.external_id of the person it is about
    type: str  # one of EVENT_TYPES
    ts: datetime
    campaign_external_id: str | None = None
    message_id: str | None = None
    delivered_ts: datetime | None = None  # when the email that was opened/clicked was delivered
    user_agent: str | None = None
    ip: str | None = None
    link_id: str | None = None
    org_domain: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)  # minutes_attended, question text, bounce type, ...


@dataclass
class RawEnrollment:
    """A person's live state in a platform sequence/campaign (the platform's own record)."""

    platform: str
    record_external_id: str
    campaign_external_id: str
    status: str  # active | paused | completed
    next_step_at: datetime | None = None


@dataclass
class RawMessage:
    message_id: str
    thread_id: str
    sender: str
    to: str
    sent_at: datetime
    direction: str  # inbound | outbound
    subject: str
    body: str
    automated: bool = False  # out-of-office and other automatic replies


@dataclass
class RawThread:
    thread_id: str
    contact_email: str
    subject: str
    messages: list[RawMessage] = field(default_factory=list)


@dataclass
class Bundle:
    """Everything the adapters read from a dataset directory in one pass."""

    as_of: date
    campaigns: list[RawCampaign] = field(default_factory=list)
    records: list[RawRecord] = field(default_factory=list)
    events: list[RawEvent] = field(default_factory=list)
    enrollments: list[RawEnrollment] = field(default_factory=list)
    threads: list[RawThread] = field(default_factory=list)
    domain_aliases: dict[str, str] = field(default_factory=dict)  # alias domain -> canonical domain
    enrichment: dict[str, dict[str, Any]] = field(default_factory=dict)  # raw email -> stand-in lookup row
    webinar: dict[str, Any] | None = None
    conference: dict[str, Any] | None = None  # {"event":..., "csv_rows":[...], "images":[...]}
    chatbot: dict[str, Any] | None = None  # {"conversations":[...]}
    dataset_dir: str = ""
