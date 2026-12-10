
"""Approved knowledge, Q&A set, chatbot conversations and voice samples (all SYNTHETIC, fictional)."""

from __future__ import annotations

import random
from datetime import date

from .vocab import FIRST_NAMES, LAST_NAMES, ORG_STEMS, PRODUCT_NAMES

# (source_doc, text). Qualitative only: no prices, no promised dates.
PASSAGES: list[tuple[str, str]] = [
    ("oti_overview.md", "OTI is the CellarisBio target interrogation platform. It reports ligand engagement with a "
     "membrane or intracellular target in live cells through a proximity-based luminescent readout, so signalling "
     "can be followed without lysing the sample."),
    ("oti_overview.md", "OTI is configured for GPCRs, kinases, ion channels, nuclear receptors and transporters. "
     "Targets outside these classes can be discussed with the application scientists, but are assessed case by case."),
    ("oti_assay_format.md", "OTI runs in 96-well, 384-well and 1536-well plates with adherent or suspension cells. "
     "Cells are engineered to carry a tagged version of the target, or a cell line supplied by CellarisBio is used."),
    ("oti_overview.md", "Because the OTI readout is non-destructive, it can record binding kinetics in real time, "
     "including association and dissociation, rather than a single endpoint."),
    ("oti_workflow.md", "A typical OTI project has four steps: target and cell system selection, assay setup with a "
     "pilot plate, the main screen or profiling run, and data review together with the customer."),
    ("oti_assay_format.md", "OTI is read on standard plate readers with luminescence detection; no custom optics are "
     "needed. A compatibility list for common readers is shared during onboarding."),
    ("data_formats.md", "OTI results are delivered as CSV tables with plate maps, normalised responses and curve-fit "
     "parameters, plus PDF summary reports. Raw plate files are provided on request."),
    ("oti_use_cases.md", "Typical uses of OTI include GPCR signalling studies, selectivity profiling of kinase "
     "inhibitors, ion channel screening and hit confirmation in lead discovery."),
    ("oti_use_cases.md", "Compared with endpoint lysate assays, OTI keeps cells intact, so the same well can be "
     "monitored over time and fewer wells are needed per experiment."),
    ("reagents_overview.md", "MICRO-TAG® Reagents are ready-to-use labelling kits that attach a small detection tag "
     "to a protein of interest, so it can be tracked in OTI or in standard plate-based assays."),
    ("reagents_overview.md", "MICRO-TAG® Reagents are supplied as kits with the tag substrate, buffer and a "
     "positive-control construct. Kits come in pack sizes for pilot work and larger sizes for screening."),
    ("reagents_handling.md", "MICRO-TAG® Reagents should be stored frozen and protected from light. Once thawed, "
     "aliquot the material and avoid repeated freeze-thaw cycles. The kit insert lists the shelf life per component."),
    ("reagents_handling.md", "The reagents work with common mammalian expression systems and are used with HEK-type "
     "and CHO-type cell lines. Primary cells and neurons can be used with extra optimisation."),
    ("reagents_protocol.md", "The reagent protocol has three parts: express the tagged construct, add the substrate "
     "and read luminescence. A protocol sheet and a short video are included with each kit."),
    ("reagents_support.md", "If the signal is low, check expression level, substrate freshness and cell density first. "
     "The technical support team can review plate maps and raw reads sent by email."),
    ("product_guide.md", "Customers who want to run assays themselves choose MICRO-TAG® Reagents; customers who "
     "prefer to hand over the experiment choose MICRO-TAG® Services."),
    ("services_overview.md", "MICRO-TAG® Services is the CellarisBio contract offering in which our scientists run "
     "the assays for you, from construct design to the final report."),
    ("services_scope.md", "The services cover assay development, pilot studies, screening runs and compound "
     "profiling. Each project starts with a scoping call to agree the target, the goals and the deliverables."),
    ("services_scope.md", "Turnaround for services depends on the target, the cell system and the project size. "
     "Pilot studies are the shortest, full screening campaigns take longer, and the project plan sets the "
     "schedule once the work is scoped."),
    ("services_handling.md", "Customer compounds and data are handled under a confidentiality agreement, and a CDA "
     "can be put in place before any sample is shared. Samples are tracked from receipt to disposal."),
    ("services_reporting.md", "A services project ends with a written report: methods, plate maps, normalised data, "
     "curve fits and a scientific summary. A review call walks through the findings."),
    ("services_handling.md", "Compounds are shipped as solutions or dry powder in labelled tubes or plates. A "
     "submission sheet lists identity, concentration and solvent for each sample."),
    ("services_scope.md", "Assays for new targets can be developed as a service. The first step is a feasibility "
     "check on the target and a suitable cell system."),
    ("support.md", "Technical questions go to the support team by email or through the website form. Replies come "
     "from application scientists on working days."),
    ("oti_workflow.md", "New OTI customers receive onboarding: a setup call, a reader compatibility check and a "
     "walkthrough of the first plate."),
    ("data_formats.md", "Raw data from reagent-based assays can be exported from the plate reader as CSV or XLSX. "
     "CellarisBio provides analysis templates for common curve-fitting tools."),
    ("resources.md", "CellarisBio runs periodic webinars on OTI and posts application notes and recorded sessions on "
     "its website for registered visitors."),
    ("quality.md", "Reagent lots are quality-checked for signal window and consistency, and a certificate of "
     "analysis is supplied with each lot."),
    ("quality.md", "OTI, MICRO-TAG® Reagents and MICRO-TAG® Services are for research use only and are not "
     "intended for diagnostic or therapeutic procedures."),
    ("product_guide.md", "A quick guide: choose OTI when live-cell kinetics matter, MICRO-TAG® Reagents for "
     "in-house labelling work, and MICRO-TAG® Services when you want CellarisBio to run the study."),
]

# passage number (1-based) -> list of (question, keywords). Keywords are lower-case phrases inside that passage.
QA: dict[int, list[tuple[str, list[str]]]] = {
    1: [("What does OTI actually do?", ["live cells", "proximity-based"]),
        ("How can I watch ligand binding in cells without breaking them open?", ["without lysing"])],
    2: [("Which receptor families can OTI be set up for?", ["gpcrs", "ion channels"]),
        ("We work on a protease. Is that something you support?", ["case by case"])],
    3: [("What plates and cell types does OTI work with?", ["384-well", "adherent or suspension"]),
        ("Do I have to engineer my own cells for OTI?", ["tagged version of the target", "cell line supplied"])],
    4: [("Can OTI show how fast a compound binds and leaves?", ["real time", "dissociation"])],
    5: [("Walk me through how an OTI project goes.", ["four steps", "pilot plate"]),
        ("Is there a trial run before the full OTI screen?", ["pilot plate"])],
    6: [("Do I need special equipment to read OTI?", ["plate readers", "luminescence detection"])],
    7: [("What file types come back with OTI results?", ["csv tables", "pdf summary"]),
        ("Will I get fitted curves or just raw numbers from OTI?", ["curve-fit parameters"])],
    8: [("What are people usually using OTI for?", ["selectivity profiling", "hit confirmation"])],
    9: [("Why would I pick OTI over a lysate endpoint assay?", ["keeps cells intact", "over time"])],
    10: [("What are MICRO-TAG Reagents?", ["labelling kits", "detection tag"]),
         ("How do the reagents let me track my protein?", ["small detection tag"])],
    11: [("What is in a reagent kit?", ["positive-control construct", "tag substrate"]),
         ("Do the reagents come in different quantities?", ["pack sizes"])],
    12: [("How should I store the reagents?", ["stored frozen", "protected from light"]),
         ("Can I thaw and refreeze a kit several times?", ["freeze-thaw"])],
    13: [("Which cell lines work with the reagents?", ["hek-type", "cho-type"])],
    14: [("How many steps is the reagent protocol?", ["three parts", "read luminescence"]),
         ("Is there written guidance supplied with the kit?", ["protocol sheet"])],
    15: [("My signal is weak, what should I check?", ["cell density", "expression level"])],
    16: [("Reagents or Services: how do I decide?", ["run assays themselves", "hand over"])],
    17: [("What does MICRO-TAG Services include?", ["contract offering", "construct design"]),
         ("Can CellarisBio run the experiments on my behalf?", ["our scientists run the assays"])],
    18: [("What kinds of work are covered under the service?", ["compound profiling", "screening runs"]),
         ("How does a services engagement begin?", ["scoping call"])],
    19: [("What affects turnaround for services work?", ["project size", "cell system"]),
         ("Who sets the schedule for a service project?", ["project plan"])],
    20: [("How are my compounds and data kept confidential?", ["confidentiality agreement"]),
         ("Are samples traced while they are in your lab?", ["tracked from receipt to disposal"])],
    21: [("What does the final deliverable of a service study look like?", ["written report", "scientific summary"])],
    22: [("How do I send my compounds to you?", ["submission sheet", "dry powder"])],
    23: [("Can you build an assay for a target you have not done before?", ["feasibility check", "new targets"])],
    24: [("Who answers technical questions?", ["support team", "application scientists"]),
         ("Is there a web form for support requests?", ["website form"])],
    25: [("What help do new OTI users get when starting out?", ["setup call", "first plate"])],
    26: [("Can I export my reagent assay data and analyse it myself?", ["analysis templates", "csv or xlsx"])],
    27: [("Do you offer any educational material?", ["application notes", "recorded sessions"])],
    28: [("How do you make sure reagent lots are consistent?", ["certificate of analysis", "signal window"])],
    29: [("Can I use these products for patient diagnosis?", ["research use only", "diagnostic"])],
    30: [("Which product fits if I mainly need live-cell kinetics?", ["live-cell kinetics"]),
         ("Which offering is best if I want you to run the whole study?", ["run the study"])],
}

OUT_OF_SCOPE = [
    "How much does an OTI screening campaign cost?",
    "Can you send me a price list for the reagent kits?",
    "Is there a discount if we order several kits?",
    "What is the monthly fee for the services programme?",
    "Can you guarantee my project will be finished by the end of next month?",
    "What is the exact delivery date for a custom assay I order today?",
    "How many weeks will my screening campaign take from signature to report?",
    "Is OTI better than the assay platforms from your competitors?",
    "Why is your product superior to the other labelling kits on the market?",
    "Does a rival company's platform give worse data than yours?",
    "Is our planned experiment compliant with the export regulations of my country?",
    "Can you tell me whether we need an ethics licence to use these products in our lab?",
    "What is the weather like in Boston this week?",
    "Who won the football match last night?",
    "Can you recommend a good restaurant near the conference venue?",
]

INTEREST = {"OTI": "OTI", "MT_REAGENTS": "Reagents", "MT_SERVICES": "Services"}


def build_passages() -> list[dict]:
    return [{"id": f"kb_{i:03d}", "source_doc": doc, "text": text} for i, (doc, text) in enumerate(PASSAGES, 1)]


def build_questions(rng: random.Random) -> tuple[list[dict], list[dict]]:
    items: list[tuple[str, bool, list[str], list[str]]] = []
    for n, qs in QA.items():
        for text, kws in qs:
            items.append((text, True, [f"kb_{n:03d}"], kws))
    items += [(t, False, [], []) for t in OUT_OF_SCOPE]
    rng.shuffle(items)
    questions, truth = [], []
    for i, (text, in_scope, pids, kws) in enumerate(items, 1):
        qid = f"q_{i:03d}"
        questions.append({"id": qid, "text": text})
        truth.append({"question_id": qid, "in_scope": in_scope, "expected_passage_ids": pids,
                      "expected_keywords": kws})
    return questions, truth


# ---- chatbot conversations ---------------------------------------------------------------------------

OFFER_QUESTIONS = {
    "OTI": ["What target classes can OTI be used with?", "Does OTI need a special plate reader?",
            "Can OTI follow binding in real time?"],
    "Reagents": ["How should the MICRO-TAG® Reagents be stored?", "Which cell lines do the reagents work with?",
                 "What comes in a reagent kit?"],
    "Services": ["How does a MICRO-TAG® Services project usually start?",
                 "What does the final report of a services project contain?",
                 "How do I ship compounds to you?"],
}
INTEREST_PHRASE = {
    "OTI": ["OTI", "the OTI platform"],
    "Reagents": ["MICRO-TAG® Reagents", "your MICRO-TAG® reagent kits"],
    "Services": ["MICRO-TAG® Services", "your MICRO-TAG® contract services"],
}
ESCALATION_TEXT = {
    "quote": ["Could you send me a quote for this?", "I would like to request a quote, please."],
    "custom_project": ["We also have a custom project in mind and would like someone to scope it with us.",
                       "I would like to discuss a custom project with your team."],
    "cda": ["Before we share details we would need a CDA in place, so could someone send one over?",
            "Please arrange a CDA for us to sign first."],
}


def _conversation(rng: random.Random, p: dict, org_name: str, interest: str, reason: str | None) -> list[dict]:
    name, email, area = f"{p['first']} {p['last']}", p["email"], p["focus"]
    topic = rng.choice(INTEREST_PHRASE[interest])
    question = rng.choice(OFFER_QUESTIONS[interest])
    esc = rng.choice(ESCALATION_TEXT[reason]) if reason else None
    style = rng.randrange(4)
    if style == 0:
        turns = [f"Hello! I'm {name} from {org_name}. My email is {email}. We work on {area} and I'm interested "
                 f"in {topic}. {question}"]
    elif style == 1:
        turns = [f"Hi there, I'm {name}.", f"I work at {org_name} on {area}.",
                 f"We are looking at {topic}. You can reach me at {email}.", question]
    elif style == 2:
        turns = [f"Good morning, thanks for having this chat. {question}",
                 f"Thanks. My name is {name} ({email}) and I'm at {org_name}.",
                 f"Our research area is {area}, and we are interested in {topic}."]
    else:
        turns = [f"Hi, this is {name}, {org_name}. Research area: {area}.", f"Interested in {topic}. {question}",
                 f"Happy to share my email for follow-up: {email}. Thank you!"]
    if esc:
        turns.append(esc)
    elif rng.random() < 0.5:
        turns.append("Great, thanks for the help.")
    return [{"role": "user", "text": t} for t in turns]


def build_conversations(rng: random.Random, people: list[dict], orgs: list[dict]) -> tuple[list[dict], dict]:
    org_by_id = {o["id"]: o for o in orgs}
    leads = [p for p in people if p["archetype"] == "chatbot_lead"]
    reasons: list[str | None] = ["quote", "quote", "custom_project", "custom_project", "cda", "cda"]
    reasons += [None] * (len(leads) - len(reasons))
    rng.shuffle(reasons)
    convs, truth = [], {}
    for i, (p, reason) in enumerate(zip(leads, reasons, strict=True), 1):
        cid = f"conv_{i:03d}"
        interest = INTEREST[p["deal_type"]]
        org_name = org_by_id[p["org_id"]]["name"]
        convs.append({"id": cid, "turns": _conversation(rng, p, org_name, interest, reason)})
        truth[cid] = {
            "true_person_id": p["pid"],
            "lead": {"name": f"{p['first']} {p['last']}", "email": p["email"], "organisation": org_name,
                     "research_area": p["focus"], "interest": interest},
            "qualified": True, "escalated": reason is not None, "escalation_reason": reason,
        }
    return convs, truth


# ---- voice samples -----------------------------------------------------------------------------------

def _recipient(rng: random.Random) -> tuple[str, str, str]:
    return rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES), f"{rng.choice(ORG_STEMS)} Labs"


TOPICS = [
    ("OTI", "live-cell target engagement", "GPCR signalling"),
    ("OTI", "binding kinetics in real time", "ion channel screening"),
    ("MICRO-TAG® Reagents", "labelling kits for plate assays", "kinase profiling"),
    ("MICRO-TAG® Reagents", "ready-to-use detection tags", "membrane transporter assays"),
    ("MICRO-TAG® Services", "assay runs handled by our scientists", "hit confirmation"),
    ("MICRO-TAG® Services", "compound profiling as a contract service", "lead discovery"),
]
E_OPEN = [
    "Quick note after seeing {org} on the attendee list.",
    "Quick note to follow up on our earlier exchange about {area}.",
    "Quick note from my side, since your work on {area} came up this week.",
]
E_BODY = [
    "We have been using {prod} for {what}, and a few teams working on {area} have found it a simple fit.",
    "{prod} covers {what}. For groups in {area}, it tends to cut the manual work in the assay setup.",
    "Our {prod} setup is built around {what}, which people in {area} ask us about quite often.",
]
E_MID = [
    "It runs on the plate readers most labs already own, so there is nothing new to install.",
    "Nothing exotic is needed on your side, and our application scientists are around if questions come up.",
    "The data comes back in plain CSV, so it drops straight into whatever analysis you already use.",
]
E_ASK = [
    "Happy to set up a 20-minute call this week. Would Thursday work for you?",
    "Happy to send a short application note if that would help. Shall I do that?",
    "Happy to walk you through a worked example. Could you tell me which day suits you?",
]
E_SUBJ = ["Quick note on {prod}", "{prod} and {area}", "Following up, {first}", "A short idea for {org}"]

C_OPEN = [
    "Thank you for your interest in the CellarisBio portfolio, and for the time you have given our team.",
    "We are writing to follow up on your recent enquiry regarding our research tools and services.",
    "It was a pleasure to see your organisation, {org}, among the participants of our recent activities.",
]
C_BODY = [
    "CellarisBio offers {prod}, which supports {what} and is used by research groups active in {area}.",
    "Our portfolio includes {prod}, designed for {what}, and many of our customers work in {area}.",
]
C_MID = [
    "All products are provided for research use only. Our application scientists are available to discuss how "
    "the technology could be adapted to your experimental workflow and to the systems you routinely use.",
    "Our scientific team would be glad to review your current approach and explain how the offering fits "
    "established laboratory practice, including the supported plate formats and the data deliverables.",
]
C_EXTRA = [
    "Each engagement begins with a scoping discussion in which the objectives, the target class and the expected "
    "deliverables are agreed in writing, so that all parties share the same understanding of the work.",
    "Results are provided in standard formats together with a concise scientific summary, and our team remains "
    "available after delivery to review the findings with you and answer any technical questions.",
]
C_ASK = [
    "We would be grateful if you could let us know a convenient time for an introductory discussion.",
    "Please let us know whether you would like us to arrange a brief scientific consultation at your convenience.",
]
C_CLOSE = ["Should you have any questions in the meantime, please do not hesitate to contact us.",
           "We look forward to hearing from you and remain at your disposal for any further information."]
C_SUBJ = ["CellarisBio: information on {prod}", "Introduction to {prod} for {org}",
          "Follow-up regarding {prod}"]


def _words(text: str) -> int:
    return len(text.split())


def _elmar(rng: random.Random) -> dict:
    for _ in range(50):
        first, last, org = _recipient(rng)
        prod, what, area = rng.choice(TOPICS)
        ctx = {"first": first, "org": org, "prod": prod, "what": what, "area": area}
        parts = [rng.choice(E_OPEN), rng.choice(E_BODY), rng.choice(E_MID), rng.choice(E_ASK)]
        body = f"Hi {first},\n\n" + " ".join(p.format(**ctx) for p in parts) + "\n\nBest,\nElmar"
        if 60 <= _words(body) <= 110:
            return {"subject": rng.choice(E_SUBJ).format(**ctx), "body": body}
    raise RuntimeError("could not build an Elmar-style sample of 60-110 words")


def _corporate(rng: random.Random) -> dict:
    first, last, org = _recipient(rng)
    prod, what, area = rng.choice(TOPICS)
    ctx = {"first": first, "org": org, "prod": prod, "what": what, "area": area}
    parts = [rng.choice(C_OPEN), rng.choice(C_BODY), rng.choice(C_MID), rng.choice(C_EXTRA),
             rng.choice(C_ASK), rng.choice(C_CLOSE)]
    body = (f"Dear Dr. {last},\n\n" + " ".join(p.format(**ctx) for p in parts)
            + "\n\nKind regards,\nThe CellarisBio Team")
    return {"subject": rng.choice(C_SUBJ).format(**ctx), "body": body}


def build_content(rng: random.Random, people: list[dict], orgs: list[dict], as_of: date | str) -> dict:
    passages = build_passages()
    questions, qa_truth = build_questions(rng)
    conversations, conv_truth = build_conversations(rng, people, orgs)
    assert set(PRODUCT_NAMES) == set(INTEREST)
    return {
        "passages": passages, "questions": questions, "qa_truth": qa_truth,
        "conversations": conversations, "conversations_truth": conv_truth,
        "voice_elmar": [_elmar(rng) for _ in range(30)],
        "voice_corporate": [_corporate(rng) for _ in range(20)],
    }
