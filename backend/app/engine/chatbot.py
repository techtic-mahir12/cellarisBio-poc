"""M7 website chatbot: grounded answers, refusal, rule-based lead capture, escalation (W5 input)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from email_validator import EmailNotValidError, validate_email
from sqlalchemy.orm import Session

from app.engine.retrieval import coverage, load_cfg, norm_email, retrieve
from app.models import Action, ChatMessage, ChatSession, Contact
from app.tenancy import add, tq

LEAD_FIELDS = ("name", "email", "organisation", "research_area", "interest")
_CAP = r"[A-Z][\w&'\-]*"
_NAME = re.compile(
    r"(?i:my name is|my name's|i am|i'm|this is|name:|name is)\s+"
    rf"((?:(?i:dr|prof|professor|mr|ms|mrs)\.?\s+)?{_CAP}(?:\s+(?:(?:van|de|der|von|la|le|di|da|del)\s+)*{_CAP}){{0,2}})"
)
_ORG_NAME = rf"((?:(?i:the)\s+)?{_CAP}(?:\s+(?:(?i:of|for|de|and|&)\s+)?{_CAP})*)"
_ORG = re.compile(
    r"(?i:work(?:ing)? (?:at|for|with)|affiliated with|based at|employed by|i'm with|i am with|"
    r"we are (?:at|with)|"
    r"(?:group|lab|laboratory|team|company|department) (?:is )?(?:at|in)|"
    r"organi[sz]ation(?: is|:)|company(?: is|:)|institution(?: is|:)|institute(?: is|:)|\bfrom\b|\bat\b)\s+"
    + _ORG_NAME
)
_AFTER_NAME_ORG = re.compile(r"\s*,\s*" + _ORG_NAME)
_RESEARCH = re.compile(
    r"(?i:research(?:ing)? (?:area|focus|interest|field)s?\s*(?:is|are|:)|"
    r"research(?:es|ing)? (?:on|into)|researching|"
    r"work(?:s|ing)? on|focus(?:es|ed|ing)? on|stud(?:y|ies|ying)(?: of)?|interested in studying)"
    r"\s+([^.;!?\n]{4,90})"
)
_ON_TOPIC = re.compile(r"\s+on\s+([^.;!?\n]{4,90})")
_RESEARCH_CUT = re.compile(r"\b(?:and (?:i|we)\b|and would\b|my email|please|contact me|but\b)|,", re.I)
_TITLES = re.compile(r"^(?:dr|prof|professor|mr|ms|mrs)\.?\s+", re.I)


@dataclass
class ChatReply:
    text: str
    sources: list[str] = field(default_factory=list)
    in_scope: bool = True
    escalated: bool = False
    lead: dict = field(default_factory=dict)
    session_id: int = 0


def _phrase_hit(text: str, phrases: list[str]) -> bool:
    return any(re.search(rf"\b{re.escape(p.lower())}\b", text.lower()) for p in phrases)


def _valid_email(text: str) -> str | None:
    for cand in re.findall(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+", text):
        try:
            return validate_email(cand.rstrip("."), check_deliverability=False).normalized
        except EmailNotValidError:
            continue
    return None


def extract_lead(user_turns: list[str], cfg: dict | None = None) -> dict:
    """Rule-based lead capture over the visitor's turns (later turns override earlier ones)."""
    cfg = cfg or load_cfg("chatbot")
    kw = cfg.get("interest_keywords", {})
    lead: dict = {f: None for f in LEAD_FIELDS}
    lead["deal_type"] = None
    for text in user_turns:
        if email := _valid_email(text):
            lead["email"] = email
        name_end = None
        if m := _NAME.search(text):
            lead["name"] = _TITLES.sub("", m.group(1)).strip(" .,")
            name_end = m.end()
        org_m = _ORG.search(text)
        if org_m is None and name_end is not None and (am := _AFTER_NAME_ORG.match(text, name_end)):
            org_m = am
        area = None
        if org_m:
            org = org_m.group(1).strip(" .,")
            if org and org != (lead["name"] or "") and not _is_product(org, kw):
                lead["organisation"] = org
            if m2 := _ON_TOPIC.match(text, org_m.end()):
                area = m2.group(1)
        statements = " ".join(x for x in re.split(r"(?<=[.!?])\s+", text) if not x.endswith("?"))
        if area is None and (m := _RESEARCH.search(statements)):
            area = m.group(1)
        if area:
            area = _RESEARCH_CUT.split(area)[0].strip(" ,.-")
            lead["research_area"] = area or lead["research_area"]
        for deal_type, words in kw.items():
            if _phrase_hit(text, words):
                lead["interest"] = lead["deal_type"] = deal_type
                break
    return lead


def _is_product(text: str, kw: dict) -> bool:
    low = re.sub(r"(?i)^the\s+", "", text).lower()
    return low.startswith("micro-tag") or any(low == w for ws in kw.values() for w in ws)


def is_qualified(lead: dict, cfg: dict | None = None) -> bool:
    cfg = cfg or load_cfg("chatbot")
    required = cfg.get("qualification", {}).get("required", list(LEAD_FIELDS))
    return all(lead.get(f) for f in required)


def detect_escalation(text: str, cfg: dict | None = None) -> str | None:
    cfg = cfg or load_cfg("chatbot")
    for reason, phrases in cfg.get("escalation", {}).items():
        if _phrase_hit(text, phrases):
            return reason
    return None


def _refusal_topic(text: str, cfg: dict) -> str | None:
    for topic, phrases in cfg.get("refusal_topics", {}).items():
        if _phrase_hit(text, phrases):
            return topic
    return None


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def _extractive(question: str, chunk_texts: list[str], max_sentences: int) -> str:
    """Best-overlap sentences of the top chunk, kept in their original order."""
    from app.engine.retrieval import tokens

    sents = _sentences(chunk_texts[0])
    if len(sents) <= max_sentences:
        return " ".join(sents)
    q = set(tokens(question))
    ranked = sorted(range(len(sents)), key=lambda i: (-len(q & set(tokens(sents[i]))), i))
    keep = sorted(ranked[:max_sentences])
    return " ".join(sents[i] for i in keep)


def _with_support(answer: str, question: str, hits: list, sources: list[str], n: int) -> str:
    """Append the cited passage's best-matching sentences (verbatim, so grounded) unless the answer holds them.

    The model tends to paraphrase or shorten; the passage's own wording is what a reader can check against."""
    from app.engine.retrieval import tokens

    if n <= 0:
        return answer
    chunk = next((c for c, _ in hits if c.external_id in sources), None)
    if chunk is None:
        return answer
    have = set(tokens(answer))
    new = []
    for sent in _sentences(_extractive(question, [chunk.text], n)):
        want = set(tokens(sent))
        if want and len(want & have) / len(want) < 0.6:  # not already said in the answer
            new.append(sent)
    return " ".join([answer, *new]) if new else answer


def _llm_answer(db: Session, question: str, hits: list) -> tuple[str, list[str]] | None:
    """Grounded LLM answer citing chunk ids; None when the LLM is off, fails or breaks the rules."""
    try:
        from app import llm

        if not llm.available():
            return None
        ids = [c.external_id for c, _ in hits]
        context = "\n".join(f"[{c.external_id}] {c.text}" for c, _ in hits)
        out = llm.call_json(
            "chatbot_answer",
            system=(
                "You answer questions for a life-science tools company website using ONLY the passages "
                "given. If they do not contain the answer, set in_scope to false. Cite passage ids. Answer in one to "
                "three full sentences that reuse the passages' own wording: keep their product names, numbers, "
                "nouns and verbs, and never reduce an answer to yes/no or a bare number."
            ),
            prompt=f"Passages:\n{context}\n\nQuestion: {question}",
            schema_hint='{"answer": str, "sources": [passage ids], "in_scope": bool}',
            db=db,
        )
        cited = [s for s in out.get("sources", []) if s in ids]
        if not out.get("in_scope", True) or not cited or not str(out.get("answer", "")).strip():
            return None
        return str(out["answer"]).strip(), cited
    except Exception:  # noqa: BLE001 - any LLM failure falls back to the extractive answer
        return None


def _ensure_contact(db: Session, lead: dict) -> Contact | None:
    email = lead.get("email")
    if not email:
        return None
    norm = norm_email(email)
    contact = db.scalars(tq(Contact, Contact.email_norm == norm)).first()
    if contact is None:
        parts = (lead.get("name") or "").split()
        contact = add(
            db,
            Contact(
                email_norm=norm,
                first_name=parts[0] if parts else "",
                last_name=" ".join(parts[1:]),
                research_focus=lead.get("research_area"),
                deal_type=lead.get("deal_type"),
            ),
        )
        db.flush()
    if not contact.org_id:  # a chat visitor is placed in their organisation by email domain, named from the lead
        from app.engine.identity import ensure_organisation

        ensure_organisation(db, contact, lead.get("organisation"))
    return contact


def _transcript(db: Session, session_id: int) -> list[dict]:
    rows = db.scalars(tq(ChatMessage, ChatMessage.session_id == session_id).order_by(ChatMessage.id))
    return [{"role": m.role, "text": m.text} for m in rows]


def _sync_escalation(db: Session, session: ChatSession, contact: Contact) -> None:
    transcript = _transcript(db, session.id)
    existing = [
        a
        for a in db.scalars(tq(Action, Action.contact_id == contact.id, Action.key == "escalation"))
        if a.payload_json.get("session_id") == session.id
    ]
    if existing:
        existing[0].payload_json = {**existing[0].payload_json, "transcript": transcript}
        return
    reason = session.lead_json.get("escalation_reason")
    add(
        db,
        Action(
            contact_id=contact.id,
            type="task",
            key="escalation",
            workflow="W5",
            tier=contact.tier,
            status="proposed",
            reason=f"Chatbot visitor asked for: {reason}",
            evidence_json=[
                {"rule": "W5", "session": session.id, "lead": dict(session.lead_json),
                 "transcript": [f"{m['role']}: {m['text']}" for m in transcript][-8:]}
            ],
            payload_json={
                "kind": "escalation",
                "sender_key": "elmar",
                "channel": "outlook",
                "assignee": "elmar",
                "reason": reason,
                "session_id": session.id,
                "lead": dict(session.lead_json),
                "transcript": transcript,
            },
        ),
    )


def _sync_session(db: Session, session: ChatSession, cfg: dict) -> dict:
    user_turns = [
        m.text
        for m in db.scalars(tq(ChatMessage, ChatMessage.session_id == session.id, ChatMessage.role == "user"))
    ]
    lead = extract_lead(user_turns, cfg)
    if reason := session.lead_json.get("escalation_reason"):
        lead["escalation_reason"] = reason
    session.lead_json = lead
    session.qualified = is_qualified(lead, cfg)
    contact = _ensure_contact(db, lead)
    if contact is not None:
        session.contact_id = contact.id
        if session.external_id:  # keep the source record: the chat is where this contact came from
            from app.engine.identity import attach_source

            attach_source(db, contact.id, "chatbot", session.external_id, {"lead": lead})
        if session.escalated:
            _sync_escalation(db, session, contact)
    return lead


# Defaults for replies that depend on whether the visitor already gave an email (config/chatbot.yaml may override).
_DEFAULT_MSGS = {
    "escalation_need_contact": (
        "Thank you. That is best handled by Elmar and the team directly. So that they can get back to you, "
        "could you share your name and email?"
    ),
    "refusal_known_contact": (
        "I can only answer questions about our technology and offerings from our approved knowledge, and I "
        "cannot help with that one. Is there anything else you would like to know about OTI, MICRO-TAG® "
        "Reagents or MICRO-TAG® Services?"
    ),
}


def _msg(msgs: dict, key: str) -> str:
    return str(msgs.get(key) or _DEFAULT_MSGS[key]).strip()


def answer(db: Session, session_id: int | None, text: str) -> ChatReply:
    cfg = load_cfg("chatbot")
    session = db.get(ChatSession, session_id) if session_id else None
    if session is None:
        session = add(db, ChatSession(lead_json={}))
        db.flush()
    add(db, ChatMessage(session_id=session.id, role="user", text=text, sources=[]))
    db.flush()

    reason = detect_escalation(text, cfg)
    if reason:
        session.escalated = True
        first_reason = session.lead_json.get("escalation_reason") or reason
        session.lead_json = {**session.lead_json, "escalation_reason": first_reason}

    msgs = cfg.get("messages", {})
    r_cfg = cfg.get("retrieval", {})
    sources: list[str] = []
    in_scope = True
    # The team can only follow up when it has an email: ask for it when missing, never ask twice.
    has_email = bool((session.lead_json or {}).get("email") or _valid_email(text))
    if reason:
        reply, in_scope = _msg(msgs, "escalation" if has_email else "escalation_need_contact"), False
    elif _refusal_topic(text, cfg):
        reply, in_scope = _msg(msgs, "refusal_known_contact" if has_email else "refusal"), False
    else:
        hits = retrieve(db, text, int(r_cfg.get("k", 3)))
        on_topic = bool(hits) and hits[0][1] >= float(r_cfg.get("min_score", 0.1)) and (
            coverage(text, hits[0][0].text) >= float(r_cfg.get("min_coverage", 0.0))
        )
        if not on_topic:
            strong = extract_lead([text], cfg)
            smalltalk = re.search(r"(?i)\b(thanks?|thank you|great|hello|hi|bye|cheers)\b", text)
            if "?" not in text and session.escalated and strong["email"]:
                reply = msgs["escalation"].strip()  # the email the escalation was waiting for
            elif "?" not in text and (strong["email"] or strong["name"]):
                reply = msgs["ack"].strip()  # the visitor gave a name or email
            elif "?" not in text and smalltalk:
                thanks = re.search(r"(?i)\b(thanks?|thank you|cheers)\b", text)
                reply = msgs.get("thanks" if thanks else "greeting", msgs["ack"]).strip()
            else:
                reply, in_scope = _msg(msgs, "refusal_known_contact" if has_email else "refusal"), False
        else:
            llm_out = _llm_answer(db, text, hits)
            if llm_out:
                reply, sources = llm_out
                reply = _with_support(reply, text, hits, sources, int(r_cfg.get("llm_support_sentences", 2)))
            else:
                max_s = int(r_cfg.get("max_sentences", 4))
                reply = _extractive(text, [hits[0][0].text], max_s)
                sources = [hits[0][0].external_id]
                ratio = float(r_cfg.get("secondary_ratio", 0.85))
                for chunk, score in hits[1:]:
                    if score >= ratio * hits[0][1] and coverage(text, chunk.text) >= float(
                        r_cfg.get("min_coverage", 0.0)
                    ):
                        reply += " " + _extractive(text, [chunk.text], max_s)
                        sources.append(chunk.external_id)

    add(db, ChatMessage(session_id=session.id, role="assistant", text=reply, sources=sources))
    db.flush()
    lead = _sync_session(db, session, cfg)
    db.flush()
    return ChatReply(
        text=reply,
        sources=sources,
        in_scope=in_scope,
        escalated=session.escalated,
        lead=lead,
        session_id=session.id,
    )


def process_conversation(db: Session, conv: dict) -> ChatSession:
    """Run one fixture conversation `{"id", "turns": [{"role", "text"}]}` through answer and lead capture."""
    existing = db.scalars(tq(ChatSession, ChatSession.external_id == str(conv["id"]))).first()
    if existing is not None:
        return existing
    session = add(db, ChatSession(external_id=str(conv["id"]), lead_json={}))
    db.flush()
    for turn in conv.get("turns", []):
        if turn.get("role", "user") == "user":
            answer(db, session.id, turn["text"])
    db.flush()
    return session
