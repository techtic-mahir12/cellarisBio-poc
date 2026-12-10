"""M7 chatbot and retrieval tests on a tiny SYNTHETIC knowledge file and fixed conversations."""
# ruff: noqa: E501

import json

import pytest

from app.engine import chatbot
from app.engine.retrieval import load_knowledge, retrieve
from app.models import Action, ChatMessage, ChatSession, Contact, KbChunk
from app.tenancy import tq

PASSAGES = [
    {"id": "kb_01", "source_doc": "oti.md",
     "text": "OTI is an optical tissue imaging technology that maps protein expression across whole tissue sections."},
    {"id": "kb_02", "source_doc": "reagents.md",
     "text": "MICRO-TAG Reagents are antibody conjugates for multiplexed staining of fixed cells and tissue."},
    {"id": "kb_03", "source_doc": "services.md",
     "text": "MICRO-TAG Services is a contract laboratory offering that runs staining and analysis for customers."},
    {"id": "kb_04", "source_doc": "support.md",
     "text": "Sample shipping requires fixed tissue sections stored at four degrees and shipped on ice packs."},
]


@pytest.fixture()
def kb(db, tmp_path):
    (tmp_path / "kb").mkdir()
    (tmp_path / "kb" / "knowledge.json").write_text(json.dumps({"passages": PASSAGES}))
    load_knowledge(db, tmp_path)
    return tmp_path


def test_load_is_idempotent_and_retrieval_ranks_right_passage(db, kb):
    assert load_knowledge(db, kb) == 4
    assert len(db.scalars(tq(KbChunk)).all()) == 4
    top = retrieve(db, "What does OTI image in tissue sections?", k=3)
    assert top[0][0].external_id == "kb_01"
    assert top[0][1] > top[1][1]
    assert retrieve(db, "how do I ship my samples on ice", k=1)[0][0].external_id == "kb_04"
    assert len(db.scalars(tq(KbChunk)).first().embedding) > 0


def test_answer_cites_sources(db, kb):
    r = chatbot.answer(db, None, "What are the reagents antibody conjugates used for?")
    assert r.in_scope and r.sources == ["kb_02"]
    assert "antibody conjugates" in r.text
    msgs = db.scalars(tq(ChatMessage, ChatMessage.session_id == r.session_id)).all()
    assert [m.role for m in msgs] == ["user", "assistant"] and msgs[1].sources == ["kb_02"]


@pytest.mark.parametrize(
    "question",
    [
        "How much does OTI cost?",
        "What is the timeline for a project with you?",
        "Are you better than a competitor like Acme Imaging?",
        "What is the weather in Paris today?",
    ],
)
def test_out_of_scope_refused(db, kb, question):
    r = chatbot.answer(db, None, question)
    assert not r.in_scope and r.sources == []
    assert "connect you with the team" in r.text


def test_llm_answer_grounded_and_fallback(db, kb, monkeypatch):
    from app import llm

    monkeypatch.setattr(llm, "available", lambda: True, raising=False)
    monkeypatch.setattr(
        llm, "call_json",
        lambda *a, **k: {"answer": "OTI maps protein expression [kb_01].", "sources": ["kb_01", "bogus"], "in_scope": True},
        raising=False,
    )
    r = chatbot.answer(db, None, "What does OTI do with tissue?")
    assert r.sources == ["kb_01"] and r.text.startswith("OTI maps")

    def boom(*a, **k):
        raise RuntimeError("down")

    monkeypatch.setattr(llm, "call_json", boom, raising=False)
    r = chatbot.answer(db, None, "What does OTI do with tissue?")
    assert r.in_scope and r.sources == ["kb_01"]  # fell back to the extractive answer


ESCALATING = {
    "id": "c1",
    "turns": [
        {"role": "user", "text": "Hi, my name is Maria Lopez and my email is Maria.Lopez+web@acme-bio.org."},
        {"role": "user", "text": "I work at Acme Biosciences. My research area is T cell exhaustion."},
        {"role": "user", "text": "We are interested in OTI. Could you send us a quote for a custom project?"},
    ],
}
PLAIN = {
    "id": "c2",
    "turns": [
        {"role": "user", "text": "Hello, I'm John Smith from Beta Labs. Email: john.smith@betalabs.com"},
        {"role": "user", "text": "My research area is single-cell proteomics."},
        {"role": "user", "text": "I'm interested in your reagents."},
    ],
}
PARTIAL = {
    "id": "c3",
    "turns": [{"role": "user", "text": "My name is Ada King, ada@kinglab.org. What does OTI do?"}],
}


def test_lead_capture_qualification_and_escalation(db, kb):
    s = chatbot.process_conversation(db, ESCALATING)
    lead = s.lead_json
    assert lead["name"] == "Maria Lopez" and lead["email"] == "Maria.Lopez+web@acme-bio.org"
    assert lead["organisation"] == "Acme Biosciences"
    assert lead["research_area"] == "T cell exhaustion"
    assert lead["interest"] == "OTI" and lead["deal_type"] == "OTI"
    assert s.qualified and s.escalated and lead["escalation_reason"] == "quote"
    contact = db.get(Contact, s.contact_id)
    assert contact.email_norm == "maria.lopez@acme-bio.org"
    acts = db.scalars(tq(Action, Action.key == "escalation")).all()
    assert len(acts) == 1 and acts[0].type == "task" and acts[0].workflow == "W5"
    assert acts[0].payload_json["transcript"][0]["role"] == "user"
    assert len(acts[0].payload_json["transcript"]) == 6  # 3 visitor turns + 3 replies
    assert chatbot.process_conversation(db, ESCALATING).id == s.id  # idempotent
    assert len(db.scalars(tq(ChatSession)).all()) == 1


def test_no_escalation_and_reagent_interest(db, kb):
    s = chatbot.process_conversation(db, PLAIN)
    assert s.lead_json["interest"] == "MT_REAGENTS" and s.lead_json["organisation"] == "Beta Labs"
    assert s.lead_json["research_area"] == "single-cell proteomics"
    assert s.qualified and not s.escalated
    assert db.scalars(tq(Action)).all() == []  # follow-up actions belong to the W5 workflow


def test_partial_lead_not_qualified_and_cda_detected(db, kb):
    s = chatbot.process_conversation(db, PARTIAL)
    assert not s.qualified and s.lead_json["name"] == "Ada King"
    assert chatbot.detect_escalation("Can we sign a CDA first?") == "cda"
    assert chatbot.detect_escalation("Please tell me about Wanda") is None
    assert chatbot.is_qualified({f: "x" for f in chatbot.LEAD_FIELDS})


def test_lead_phrasings(db):
    turns = [
        ["Hi there, I'm Yusuf Whitlock.", "I work at Yellowstone Discovery Labs on GPCR signalling in neurons.",
         "We are looking at OTI. You can reach me at y.w@yellowstone.example."],
        ["Hi, this is Philippa Ashgrove, Yewdale Research Centre. Research area: antibody-drug target validation.",
         "Interested in your MICRO-TAG\u00ae reagent kits."],
        ["Hello! I'm Neve Ingram from Birchcombe Biologics. We work on kinase inhibitor profiling and I'm interested in services."],
    ]
    a, b, c = (chatbot.extract_lead(t) for t in turns)
    assert (a["organisation"], a["research_area"], a["interest"]) == (
        "Yellowstone Discovery Labs", "GPCR signalling in neurons", "OTI")
    assert (b["organisation"], b["research_area"], b["deal_type"]) == (
        "Yewdale Research Centre", "antibody-drug target validation", "MT_REAGENTS")
    assert (c["organisation"], c["research_area"], c["deal_type"]) == (
        "Birchcombe Biologics", "kinase inhibitor profiling", "MT_SERVICES")


def test_paraphrased_question_uses_synonyms_and_refuses_unrelated(db, kb):
    r = chatbot.answer(db, None, "How do I send in my tissue sections?")
    assert r.in_scope and "kb_04" in r.sources
    assert not chatbot.answer(db, None, "Who won the football match last night?").in_scope
    assert not chatbot.answer(db, None, "Is OTI superior to rival platforms?").in_scope


def test_chat_visitor_is_placed_in_an_organisation_by_email_domain(db):
    from app.engine import chatbot
    from app.models import Organization

    c = chatbot._ensure_contact(db, {"email": "ann@new-lab.example", "name": "Ann Lee", "organisation": "New Lab"})
    assert c.org_id and db.get(Organization, c.org_id).name == "New Lab"
    again = chatbot._ensure_contact(db, {"email": "bob@new-lab.example", "name": "Bob Ray"})
    assert again.org_id == c.org_id  # the known organisation is reused, not duplicated


def test_a_plain_greeting_is_greeted_not_treated_as_lead_details(db):
    from app.engine import chatbot

    r = chatbot.answer(db, None, "hi")
    assert "noted your details" not in r.text and r.text.startswith("Hello")


def test_escalation_asks_for_an_email_once_and_passes_the_request_on_when_it_arrives(db, kb):
    r = chatbot.answer(db, None, "Can I get a quote for a custom project?")
    assert not r.in_scope and "could you share your name and email" in r.text.lower()
    assert "get back to you by email" not in r.text  # no promise the team cannot keep yet
    r2 = chatbot.answer(db, r.session_id, "I'm Ada King, ada@kinglab.org")
    assert "passed your request on" in r2.text
    assert len(db.scalars(tq(Action, Action.key == "escalation")).all()) == 1


def test_refusal_does_not_ask_again_for_an_email_already_given(db, kb):
    r = chatbot.answer(db, None, "My name is Ada King, ada@kinglab.org")
    r2 = chatbot.answer(db, r.session_id, "What is the weather in Paris today?")
    assert not r2.in_scope and "email" not in r2.text.lower()
    r3 = chatbot.answer(db, None, "What is the weather in Paris today?")
    assert "name and email" in r3.text  # a new visitor is still offered the team
