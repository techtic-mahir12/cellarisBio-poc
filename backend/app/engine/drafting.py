"""M6 AI drafting: voice style cards, grounded drafts, grounding checker, template fallback."""

from __future__ import annotations

import json
import re
from collections import Counter
from statistics import median
from typing import Any

from sqlalchemy.orm import Session

from app.engine.retrieval import load_cfg, retrieve
from app.models import Contact, Deal, Draft, EmailMessage, Organization
from app.tenancy import add, tq

_WORD = re.compile(r"[A-Za-z][A-Za-z'’\-]*|[.!?]|\n")
_ABBREV = {"dr", "prof", "mr", "ms", "mrs", "al", "e.g", "i.e", "vs", "st"}
_MONTHS = (
    "January|February|March|April|May|June|July|August|September|October|November|December|"
    "Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
)
_DATES = [
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{_MONTHS})\b(?:,?\s+\d{{4}})?"),
    re.compile(rf"\b(?:{_MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\b(?:,?\s+\d{{4}})?"),
    re.compile(rf"\b(?:{_MONTHS})\s+\d{{4}}\b"),
]
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_QUOTED = re.compile(r"[\"“]([^\"”]{3,}?)[\"”]")
_GREET = re.compile(r"^\s*(?:hi|hello|dear|hey)\s+(?:(?:dr|prof|mr|ms|mrs)\.?\s+)?([A-Za-z][\w'\-]*)", re.I)


# --------------------------------------------------------------------------- style cards
def _words(text: str) -> list[str]:
    return re.findall(r"[a-z][a-z'\-]*", text.lower())


def build_style_card(samples: list[dict]) -> dict:
    """Greeting, length range, tone words, sign-off, typical phrases and 3 few-shot examples from samples."""
    cfg = load_cfg("drafting").get("style", {})
    stop = set(cfg.get("stopwords", []))
    bodies = [s.get("body", "") for s in samples if s.get("body")]
    if not bodies:
        raise ValueError("no sample emails")
    greet_words: Counter = Counter()
    closings: Counter = Counter()
    sigs: Counter = Counter()
    for b in bodies:
        lines = [ln.strip() for ln in b.strip().splitlines() if ln.strip()]
        if m := re.match(r"(?i)(hi|hello|dear|hey|good (?:morning|afternoon))\b", lines[0]):
            greet_words[m.group(1).capitalize()] += 1
        if len(lines) >= 3 and lines[-2].endswith(","):
            closings[lines[-2]] += 1
            sigs[lines[-1]] += 1
        elif lines[-1].endswith(","):
            closings[lines[-1]] += 1
    greeting = f"{greet_words.most_common(1)[0][0] if greet_words else 'Hello'} {{first_name}},"
    closing = closings.most_common(1)[0][0] if closings else "Best regards,"
    signature = sigs.most_common(1)[0][0] if sigs else ""
    lengths = sorted(len(_words(b)) for b in bodies)
    med = float(median(lengths))
    pct = lambda p: lengths[min(len(lengths) - 1, int(p * len(lengths)))]  # noqa: E731
    length = {"min": lengths[0], "max": lengths[-1], "median": round(med), "p10": pct(0.1), "p90": pct(0.9)}

    all_words = Counter(w for b in bodies for w in _words(b))
    total = max(1, sum(all_words.values()))
    tones = []
    for label, lex in cfg.get("tone_lexicon", {}).items():
        rate = sum(all_words[w] for w in lex) / total * 100
        tones.append((rate, label))
    tone_words = [label for rate, label in sorted(tones, reverse=True) if rate > 0][:3]
    doc_freq = Counter(w for b in bodies for w in set(_words(b)))
    min_df = max(2, len(bodies) * 0.2)
    common = [w for w, c in doc_freq.most_common() if w not in stop and len(w) > 3 and c >= min_df]
    tone_words += common[: int(cfg.get("max_tone_words", 8)) - len(tone_words)]

    grams: Counter = Counter()
    first_seen: dict[str, int] = {}
    for b in bodies:
        ws = _words(b)
        # ordered and unique per body, so ties never depend on hash order
        for g in dict.fromkeys(" ".join(ws[i : i + 4]) for i in range(len(ws) - 3)):
            grams[g] += 1
            first_seen.setdefault(g, len(first_seen))
    n_stop = lambda g: sum(1 for w in g.split() if w in stop)  # noqa: E731
    # Deterministic: most shared first, then the most distinctive (fewest stopwords), then first seen.
    ranked_grams = sorted(grams.items(), key=lambda kv: (-kv[1], n_stop(kv[0]), first_seen[kv[0]]))
    phrases = [g for g, c in ranked_grams if c >= max(2, len(bodies) * 0.1) and n_stop(g) < 3]
    phrases = phrases[: int(cfg.get("max_phrases", 5))]

    ranked = sorted(samples, key=lambda s: (abs(len(_words(s.get("body", ""))) - med), s.get("subject", "")))
    shots, seen = [], set()
    for s in ranked:
        if s.get("subject") not in seen:
            seen.add(s.get("subject"))
            shots.append({"subject": s.get("subject", ""), "body": s.get("body", "")})
        if len(shots) == 3:
            break
    return {
        "greeting": greeting,
        "sign_off": f"{closing}\n{signature}".strip(),
        "signature": signature,
        "length_words": length,
        "tone_words": tone_words,
        "typical_phrases": phrases,
        "few_shot": shots,
        "n_samples": len(samples),
    }


def _voice_card(voice: str) -> dict:
    return (load_cfg("voices").get("voices") or {}).get(voice) or {
        "greeting": "Hello {first_name},",
        "sign_off": "Best regards" + (",\nElmar" if voice == "elmar" else ",\nCellarisBio Team"),
        "length_words": {},
        "tone_words": [],
        "typical_phrases": [],
        "few_shot": [],
    }


# --------------------------------------------------------------------------- grounding checker
def _flatten(obj: Any) -> list[str]:
    if obj is None:
        return []
    if isinstance(obj, dict):
        return [t for v in obj.values() for t in _flatten(v)]
    if isinstance(obj, (list, tuple, set)):
        return [t for v in obj for t in _flatten(v)]
    return [str(obj)]


def _clean(text: str) -> str:
    text = text.replace("®", "").replace("™", "").replace("(R)", "").replace("’", "'")
    return text.replace("“", '"').replace("”", '"')


def _msg_id(m: Any) -> str | None:
    if isinstance(m, dict):
        return m.get("message_id") or m.get("id")
    return getattr(m, "message_id", None)


def _msg_text(m: Any) -> str:
    if isinstance(m, dict):
        return f"{m.get('subject', '')} {m.get('body', '')}"
    return f"{getattr(m, 'subject', '')} {getattr(m, 'body', '')}"


def _capitalised_candidates(text: str) -> list[str]:
    """Capitalised words that are not ordinary sentence openers."""
    toks = [(m.group(0), m.start()) for m in _WORD.finditer(text)]
    out, start, prev = [], True, ""
    for i, (tok, _) in enumerate(toks):
        if tok == "\n" or tok in ".!?":
            if tok == "\n" or prev.lower() not in _ABBREV:
                start = True
            prev = tok
            continue
        if tok[0].isupper():
            nxt = toks[i + 1][0] if i + 1 < len(toks) else ""
            if not start or (nxt[:1].isupper() and nxt not in "\n.!?") or nxt.lower() == "et":
                out.append(tok)
        start, prev = False, tok
    return out


def check_grounding(
    draft: dict, thread_messages: list, contact: dict, knowledge: list[str], deal_type: str | None
) -> list[str]:
    """Errors (empty = grounded): everything named must exist in the contact, thread or knowledge."""
    cfg = load_cfg("drafting")
    errors: list[str] = []
    subject, body = str(draft.get("subject") or ""), str(draft.get("body") or "")
    if not subject.strip() or not body.strip():
        return ["draft needs a non-empty subject and body"]
    text = _clean(f"{subject}\n{body}")

    thread_ids = {i for i in (_msg_id(m) for m in thread_messages) if i}
    parts = _flatten(contact) + [_msg_text(m) for m in thread_messages] + list(knowledge)
    corpus_raw = _clean("\n".join(parts))
    products = cfg.get("products", {})
    own = products.get(deal_type or "", {})
    corpus_raw += "\n" + _clean(str(own.get("name", "")))
    corpus = corpus_raw.lower()
    vocab = set(_words(corpus_raw)) | {w.lower() for w in cfg.get("allowed_words", [])}

    # citations
    cited = draft.get("cited_message_ids") or []
    for cid in cited:
        if cid not in thread_ids:
            errors.append(f"cited message id {cid!r} is not in the thread")
    if thread_ids and not cited and cfg.get("require_citation_when_thread", True):
        errors.append("the draft must cite at least one earlier message from the thread")

    # product names must match the deal type
    for dt, prod in products.items():
        if dt == deal_type or not deal_type:
            continue
        for pat in prod.get("patterns", []):
            if re.search(pat, text, re.I if dt != "OTI" else 0):
                errors.append(f"wrong product: {prod['name']!r} named but the deal type is {deal_type}")
                break
    if deal_type == "OTI" and re.search(r"MICRO-TAG", text, re.I):
        errors.append("wrong product: MICRO-TAG named but the deal type is OTI")

    # greeting name
    if (m := _GREET.match(_clean(body))) and contact:
        names = {str(contact.get(k, "")).lower() for k in ("first_name", "last_name")} - {""}
        if names and m.group(1).lower() not in names:
            errors.append(f"wrong name in greeting: {m.group(1)!r}")

    # names, products and other capitalised words
    seen: set[str] = set()
    for tok in _capitalised_candidates(text):
        low = tok.lower().removesuffix("'s")
        if low not in vocab and low not in seen:
            seen.add(low)
            errors.append(f"{tok!r} is not in the contact record, thread or approved knowledge")

    # dates and years
    for pat in _DATES:
        for m in pat.finditer(text):
            s = m.group(0).lower()
            plain = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b|,|\bof\s+", "", s)
            if s not in corpus and plain not in re.sub(r"(?<=\d)(?:st|nd|rd|th)\b|,|\bof\s+", "", corpus):
                errors.append(f"date {m.group(0)!r} is not in the contact record or thread")
    for m in _YEAR.finditer(text):
        if m.group(0) not in corpus and not any(m.group(0) in e for e in errors):
            errors.append(f"year {m.group(0)!r} is not in the contact record or thread")

    # quoted phrases (titles of papers, quoted statements)
    squashed = re.sub(r"\s+", " ", corpus)
    for m in _QUOTED.finditer(text):
        if re.sub(r"\s+", " ", m.group(1).lower()).strip(" .,") not in squashed:
            errors.append(f"quoted phrase {m.group(1)!r} does not appear in the contact record or thread")
    return errors


# --------------------------------------------------------------------------- drafting
def _llm_on() -> bool:
    try:
        from app import llm

        return bool(llm.available())
    except (ImportError, AttributeError):
        return False


def _trigger_kind(trigger: dict) -> tuple[str, dict]:
    t = trigger or {}
    topic = t.get("webinar_topic") or t.get("topic")
    title = t.get("poster_title") or t.get("title")
    if t.get("question") or t.get("kind") == "qa":
        return "qa", {"topic": topic}
    if title:
        return "poster", {"title": title, "event": t.get("event")}
    if topic:
        return "webinar", {"topic": topic}
    return "none", {}


def _template(card: dict, voice: str, stage: str, deal_type: str | None, contact: dict, trigger: dict,
              cited: list[str]) -> dict:
    cfg = load_cfg("drafting")
    tpl = cfg["templates"]
    product = (cfg["products"].get(deal_type or "") or {}).get("name") or cfg.get("generic_product")
    kind, slots = _trigger_kind(trigger)
    focus = contact.get("research_focus")
    fill = {
        "product": product,
        "focus_clause": f" in {focus}" if focus else "",
        "topic_clause": f" on {slots['topic']}" if slots.get("topic") else "",
        "title_clause": f", {slots['title']}," if slots.get("title") else "",
        "event_clause": f" at {slots['event']}" if slots.get("event") else "",
    }
    if kind == "poster" and slots.get("title"):
        fill["title_clause"] = f" ({slots['title']})"
    group = next((g for g, stages in cfg["stage_groups"].items() if stage in stages), "early")
    v = voice if voice in tpl["trigger_line"] else "corporate"
    first = contact.get("first_name")
    if first:
        greeting = card["greeting"].format(first_name=first)
    else:
        greeting = card["greeting"].split("{")[0].strip() + ","
    parts = [greeting, tpl["trigger_line"][v][kind].format(**fill)]
    if cited:
        parts.append(tpl["thread_line"][v])
    parts.append(tpl["group_line"][v][group].format(**fill))
    parts.append(card["sign_off"])
    return {
        "subject": tpl["subject"][kind].format(**fill),
        "body": "\n\n".join(parts),
        "cited_message_ids": cited,
        "facts_used": [x for x in (first, product, focus, slots.get("topic"), slots.get("title")) if x],
    }


def _llm_draft(db: Session, card: dict, voice: str, payload: dict, errors: list[str] | None) -> dict:
    from app import llm

    purpose, system, prompt, schema_hint = _draft_call(card, voice, payload, errors)
    return llm.call_json(purpose, system=system, prompt=prompt, schema_hint=schema_hint, db=db)


def _draft_call(card: dict, voice: str, payload: dict, errors: list[str] | None) -> tuple[str, str, str, str]:
    cfg = load_cfg("drafting")["llm"]
    prompt = (
        f"Voice style card ({voice}):\n{json.dumps(card, indent=1)}\n\n"
        f"Input (use only these facts):\n{json.dumps(payload, indent=1, default=str)}\n"
    )
    if errors:
        listed = "\n- ".join(errors)
        prompt += f"\nYour previous draft failed the grounding check. Fix every error:\n- {listed}"
    return "draft", cfg["style_rules"], prompt, cfg["schema_hint"]


def _draft_payload(facts: dict, deal_type: Any, product: Any, stage: str, trigger: dict, recent: list,
                   knowledge: list[str]) -> dict:
    return {
        "contact": facts,
        "deal_type": deal_type,
        "product_name": product,
        "stage": stage,
        "trigger": trigger or {},
        "thread": [
            {"message_id": m.message_id, "direction": m.direction, "sent_at": m.sent_at.isoformat(), "body": m.body}
            for m in recent
        ],
        "knowledge": knowledge,
    }


def prefetch_drafts(db: Session, jobs: list[tuple[int, int | None, str, dict]], workers: int | None = None) -> int:
    """Send the LLM requests of many independent drafts in parallel. The serial `draft_for` calls that follow with
    the same inputs then return at once (S12). Anything that fails here is simply redone serially."""
    from app import llm

    if not jobs or not _llm_on() or not hasattr(llm, "prefetch_json"):
        return 0
    calls: list[tuple[str, str, str, str]] = []
    for contact_id, deal_id, voice, trigger in jobs:
        try:
            draft_for(db, contact_id, deal_id, voice, trigger, collect=calls)
        except Exception:  # noqa: BLE001 - optimisation only
            continue
    return llm.prefetch_json(calls, workers) if calls else 0


def draft_for(
    db: Session,
    contact_id: int,
    deal_id: int | None,
    voice: str,
    trigger: dict,
    action_id: int | None = None,
    collect: list | None = None,
) -> Draft | None:
    cfg = load_cfg("drafting")
    contact = db.get(Contact, contact_id)
    org = db.get(Organization, contact.org_id) if contact.org_id else None
    deal = db.get(Deal, deal_id) if deal_id else None
    thread = (
        list(db.scalars(tq(EmailMessage, EmailMessage.deal_id == deal.id).order_by(EmailMessage.sent_at)))
        if deal
        else []
    )
    deal_type = (deal.deal_type if deal else None) or contact.deal_type
    stage = deal.stage if deal else "Leads"
    facts = {
        "first_name": contact.first_name,
        "last_name": contact.last_name,
        "title": contact.title,
        "organisation": org.name if org else None,
        "research_focus": contact.research_focus,
    }
    check_contact = {**facts, "trigger": trigger or {}}
    product = (cfg["products"].get(deal_type or "") or {}).get("name")
    query = " ".join(_flatten(trigger) + [product or "", facts["research_focus"] or ""]).strip()
    hits = retrieve(db, query, int(cfg.get("knowledge_chunks", 2))) if query else []
    knowledge = [c.text for c, score in hits if score > 0]
    card = _voice_card(voice)
    knowledge_check = knowledge + [card.get("sign_off", "")]
    recent = thread[-int(cfg.get("history_messages", 4)):]
    inbound = [m for m in thread if m.direction == "inbound"]
    cited = [(inbound or thread)[-1].message_id] if thread else []

    if collect is not None:  # dry run: only report the first LLM request this draft will make, write nothing
        if _llm_on():
            collect.append(_draft_call(card, voice, _draft_payload(facts, deal_type, product, stage, trigger,
                                                                  recent, knowledge), None))
        return None
    result, errors, is_template = None, [], True
    if _llm_on():
        payload = _draft_payload(facts, deal_type, product, stage, trigger, recent, knowledge)
        prev: list[str] | None = None
        for _ in range(2):
            try:
                cand = _llm_draft(db, card, voice, payload, prev)
                prev = check_grounding(cand, thread, check_contact, knowledge_check, deal_type)
            except Exception as exc:  # noqa: BLE001 - malformed or failed LLM output counts as a failed attempt
                cand, prev = None, [f"LLM call failed: {exc}"]
            if cand is not None and not prev:
                result, is_template, errors = cand, False, []
                break
            errors = prev
    if result is None:
        result = _template(card, voice, stage, deal_type, facts, trigger, cited)
        errors = check_grounding(result, thread, check_contact, knowledge_check, deal_type)

    tier3 = contact.tier == 3 or (contact.tier is None and stage in cfg.get("tier3_stages", []))
    draft = add(
        db,
        Draft(
            action_id=action_id,
            voice=voice,
            subject=str(result["subject"]),
            body=str(result["body"]),
            cited_message_ids=list(result.get("cited_message_ids") or []),
            grounding_ok=not errors,
            is_template=is_template,
            folder="outlook_drafts" if tier3 else "queue",
        ),
    )
    db.flush()
    return draft
