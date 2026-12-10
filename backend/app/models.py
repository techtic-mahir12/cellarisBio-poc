"""Database models for the CellarisBio POC (all 24 tables of the spec, plus `tenant_config`).

Tables are created from these on startup (no migrations in a POC). Every table has `id`, `tenant_id` and
`created_at`. The demo runs one tenant (`TENANT_ID`); filter through `app.tenancy`, never by hand.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.clock import utcnow
from app.db import Base

TENANT_ID = 1


class _Common:
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = mapped_column(Integer, default=TENANT_ID, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Tenant(_Common, Base):
    __tablename__ = "tenant"
    name: Mapped[str] = mapped_column(String(200))


class AppUser(_Common, Base):
    __tablename__ = "app_user"
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320))


class Sender(_Common, Base):
    __tablename__ = "sender"
    key: Mapped[str] = mapped_column(String(40), index=True)  # elmar | alexa | amanda
    name: Mapped[str] = mapped_column(String(200))
    domain: Mapped[str] = mapped_column(String(200))  # primary domain
    domains: Mapped[list] = mapped_column(JSON, default=list)  # every sending domain
    channel: Mapped[str] = mapped_column(String(40))  # outlook | apollo | instantly
    health_status: Mapped[str] = mapped_column(String(20), default="healthy")  # healthy|degraded|unhealthy
    unhealthy_domains: Mapped[list] = mapped_column(JSON, default=list)  # sending domains over threshold (G5)
    daily_cap: Mapped[int] = mapped_column(Integer, default=100)


class Organization(_Common, Base):
    __tablename__ = "organization"
    name: Mapped[str] = mapped_column(String(300))
    domain: Mapped[str] = mapped_column(String(200), index=True)
    type: Mapped[str | None] = mapped_column(String(40), nullable=True)  # academic | biotech | pharma | cro
    country: Mapped[str | None] = mapped_column(String(8), nullable=True)


class Contact(_Common, Base):
    __tablename__ = "contact"
    email_norm: Mapped[str] = mapped_column(String(320), index=True)
    first_name: Mapped[str] = mapped_column(String(120), default="")
    last_name: Mapped[str] = mapped_column(String(120), default="")
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    seniority: Mapped[str | None] = mapped_column(String(40), nullable=True)
    org_id: Mapped[int | None] = mapped_column(ForeignKey("organization.id"), nullable=True)
    research_focus: Mapped[str | None] = mapped_column(String(300), nullable=True)
    target_class: Mapped[str | None] = mapped_column(String(80), nullable=True)
    icp_score: Mapped[float] = mapped_column(Float, default=0.0)
    engagement_score: Mapped[float] = mapped_column(Float, default=0.0)  # bot-adjusted
    engagement_raw: Mapped[float] = mapped_column(Float, default=0.0)  # before the bot discount
    tier: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1 | 2 | 3
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | suppressed | merged
    deal_type: Mapped[str | None] = mapped_column(String(20), nullable=True)  # OTI | MT_REAGENTS | MT_SERVICES
    sender_key: Mapped[str | None] = mapped_column(String(40), nullable=True)
    bucket_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    primary_platform: Mapped[str | None] = mapped_column(String(40), nullable=True)


class ContactSource(_Common, Base):
    __tablename__ = "contact_source"
    contact_id: Mapped[int] = mapped_column(ForeignKey("contact.id"), index=True)
    platform: Mapped[str] = mapped_column(String(40))
    external_id: Mapped[str] = mapped_column(String(120), index=True)
    raw_json: Mapped[dict] = mapped_column(JSON, default=dict)
    first_seen: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class MergeLog(_Common, Base):
    __tablename__ = "merge_log"
    kept_id: Mapped[int] = mapped_column(Integer, index=True)
    merged_id: Mapped[int] = mapped_column(Integer, index=True)
    rule_id: Mapped[str] = mapped_column(String(10))  # D1..D6
    score: Mapped[float] = mapped_column(Float, default=1.0)
    decided_by: Mapped[str] = mapped_column(String(40), default="system")  # system | pending_review (D4)


class Suppression(_Common, Base):
    __tablename__ = "suppression"
    email_norm: Mapped[str] = mapped_column(String(320), index=True)
    reason: Mapped[str] = mapped_column(String(20))  # opt_out | bounce | complaint | manual
    source_platform: Mapped[str | None] = mapped_column(String(40), nullable=True)


class Deal(_Common, Base):
    __tablename__ = "deal"
    contact_id: Mapped[int] = mapped_column(ForeignKey("contact.id"), index=True)
    thread_ref: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    deal_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    stage: Mapped[str] = mapped_column(String(20), default="Leads")
    stage_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    ambiguous: Mapped[bool] = mapped_column(Boolean, default=False)
    win_prob: Mapped[float | None] = mapped_column(Float, nullable=True)
    win_prob_inputs: Mapped[dict] = mapped_column(JSON, default=dict)
    est_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    expected_close: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    in_review: Mapped[bool] = mapped_column(Boolean, default=False)


class EmailThread(_Common, Base):
    __tablename__ = "email_thread"
    deal_id: Mapped[int] = mapped_column(ForeignKey("deal.id"), index=True)
    thread_id: Mapped[str] = mapped_column(String(120), index=True)  # external id from the Outlook mock
    subject: Mapped[str | None] = mapped_column(String(500), nullable=True)


class EmailMessage(_Common, Base):
    __tablename__ = "email_message"
    deal_id: Mapped[int] = mapped_column(ForeignKey("deal.id"), index=True)
    thread_id: Mapped[str] = mapped_column(String(120), index=True)
    message_id: Mapped[str] = mapped_column(String(160), index=True)  # external id, e.g. "T017-m03"
    sender: Mapped[str] = mapped_column(String(320))
    sent_at: Mapped[datetime] = mapped_column(DateTime)
    direction: Mapped[str] = mapped_column(String(10))  # inbound | outbound
    automated: Mapped[bool] = mapped_column(Boolean, default=False)
    body: Mapped[str] = mapped_column(Text)


class StageChange(_Common, Base):
    __tablename__ = "stage_change"
    deal_id: Mapped[int] = mapped_column(ForeignKey("deal.id"), index=True)
    from_stage: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_stage: Mapped[str] = mapped_column(String(20))
    evidence_json: Mapped[list] = mapped_column(JSON, default=list)  # [{message_id, quote}]
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    ambiguous: Mapped[bool] = mapped_column(Boolean, default=False)
    method: Mapped[str] = mapped_column(String(10))  # llm | rule
    status: Mapped[str] = mapped_column(String(10), default="applied")  # applied | review | rejected
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class Campaign(_Common, Base):
    __tablename__ = "campaign"
    external_id: Mapped[str] = mapped_column(String(80), index=True)
    platform: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(20))  # sequence | blast | webinar | conference | chatbot
    name: Mapped[str] = mapped_column(String(300))
    topic: Mapped[str | None] = mapped_column(String(40), nullable=True)


class EngagementEvent(_Common, Base):
    __tablename__ = "engagement_event"
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contact.id"), nullable=True, index=True)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("campaign.id"), nullable=True)
    external_id: Mapped[str] = mapped_column(String(120), index=True)  # the platform's event id, e.g. "ev_000123"
    platform: Mapped[str] = mapped_column(String(40))
    type: Mapped[str] = mapped_column(String(20))  # open click reply register attend no_show qa chat
    ts: Mapped[datetime] = mapped_column(DateTime)
    is_automated: Mapped[bool] = mapped_column(Boolean, default=False)
    automated_rule: Mapped[str | None] = mapped_column(String(10), nullable=True)  # B1..B4
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)


class SequenceBucket(_Common, Base):
    __tablename__ = "sequence_bucket"
    key: Mapped[str] = mapped_column(String(300), index=True)  # "{deal_type}|T{tier}|{stage}|{sender}|{platform}|{tag}"
    deal_type: Mapped[str] = mapped_column(String(20))
    tier: Mapped[int] = mapped_column(Integer)
    stage: Mapped[str] = mapped_column(String(20))
    sender_id: Mapped[str] = mapped_column(String(40))
    cadence_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    platform: Mapped[str] = mapped_column(String(40))
    tag: Mapped[str] = mapped_column(String(40), default="intro")


class Enrollment(_Common, Base):
    __tablename__ = "enrollment"
    contact_id: Mapped[int] = mapped_column(ForeignKey("contact.id"), index=True)
    bucket_id: Mapped[int | None] = mapped_column(ForeignKey("sequence_bucket.id"), nullable=True)
    platform: Mapped[str] = mapped_column(String(40))
    external_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)  # platform sequence/campaign id
    status: Mapped[str] = mapped_column(String(10), default="active")  # active | paused | done
    next_step_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    paused_reason: Mapped[str | None] = mapped_column(String(80), nullable=True)


class Action(_Common, Base):
    __tablename__ = "action"
    contact_id: Mapped[int] = mapped_column(ForeignKey("contact.id"), index=True)
    deal_id: Mapped[int | None] = mapped_column(ForeignKey("deal.id"), nullable=True)
    type: Mapped[str] = mapped_column(String(20))  # enrol task draft linkedin_task send pause
    tier: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="proposed")  # proposed approved rejected executed blocked
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_json: Mapped[list] = mapped_column(JSON, default=list)
    workflow: Mapped[str | None] = mapped_column(String(20), nullable=True)  # cycle | W1..W5
    key: Mapped[str | None] = mapped_column(String(300), nullable=True)  # bucket key or task kind (eval compares this)
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    blocked_guard: Mapped[str | None] = mapped_column(String(10), nullable=True)  # G1..G5
    decided_by: Mapped[str | None] = mapped_column(String(20), nullable=True)  # user | claude | system
    executed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Draft(_Common, Base):
    __tablename__ = "draft"
    action_id: Mapped[int | None] = mapped_column(ForeignKey("action.id"), nullable=True, index=True)
    voice: Mapped[str] = mapped_column(String(20))  # elmar | corporate
    subject: Mapped[str] = mapped_column(String(500))
    body: Mapped[str] = mapped_column(Text)
    cited_message_ids: Mapped[list] = mapped_column(JSON, default=list)
    grounding_ok: Mapped[bool] = mapped_column(Boolean, default=True)
    is_template: Mapped[bool] = mapped_column(Boolean, default=False)
    folder: Mapped[str] = mapped_column(String(20), default="queue")  # queue | outlook_drafts


class ConferenceLead(_Common, Base):
    __tablename__ = "conference_lead"
    image_ref: Mapped[str] = mapped_column(String(300))
    extracted_json: Mapped[dict] = mapped_column(JSON, default=dict)
    field_confidence_json: Mapped[dict] = mapped_column(JSON, default=dict)
    matched_contact_id: Mapped[int | None] = mapped_column(ForeignKey("contact.id"), nullable=True)


class ChatSession(_Common, Base):
    __tablename__ = "chat_session"
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contact.id"), nullable=True)
    external_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    qualified: Mapped[bool] = mapped_column(Boolean, default=False)
    escalated: Mapped[bool] = mapped_column(Boolean, default=False)
    lead_json: Mapped[dict] = mapped_column(JSON, default=dict)


class ChatMessage(_Common, Base):
    __tablename__ = "chat_message"
    session_id: Mapped[int] = mapped_column(ForeignKey("chat_session.id"), index=True)
    role: Mapped[str] = mapped_column(String(12))  # user | assistant
    text: Mapped[str] = mapped_column(Text)
    sources: Mapped[list] = mapped_column(JSON, default=list)  # kb_chunk ids cited


class KbChunk(_Common, Base):
    __tablename__ = "kb_chunk"
    source_doc: Mapped[str] = mapped_column(String(300))
    external_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list] = mapped_column(JSON, default=list)  # JSON now; pgvector later behind Retriever


class DomainCheck(_Common, Base):
    __tablename__ = "domain_check"
    domain: Mapped[str] = mapped_column(String(200), index=True)
    spf: Mapped[str] = mapped_column(String(10), default="fail")  # pass | fail
    dkim: Mapped[str] = mapped_column(String(10), default="fail")
    dmarc: Mapped[str] = mapped_column(String(10), default="fail")
    mx: Mapped[str] = mapped_column(String(10), default="fail")
    checked_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AuditLog(_Common, Base):
    __tablename__ = "audit_log"
    actor: Mapped[str] = mapped_column(String(20))  # system | user | claude
    entity: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    event: Mapped[str] = mapped_column(String(60))  # merge, block, stage_change, route, action_executed, ...
    detail_json: Mapped[dict] = mapped_column(JSON, default=dict)


class LlmCall(_Common, Base):
    __tablename__ = "llm_call"
    purpose: Mapped[str] = mapped_column(String(60))
    model: Mapped[str] = mapped_column(String(120))
    mode: Mapped[str] = mapped_column(String(12), default="offline")  # openai | offline | stub
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)


class TenantConfig(_Common, Base):
    __tablename__ = "tenant_config"
    name: Mapped[str] = mapped_column(String(80), index=True)  # config file name, e.g. "thresholds"
    value_json: Mapped[dict] = mapped_column(JSON, default=dict)  # deep-merged over config/<name>.yaml
