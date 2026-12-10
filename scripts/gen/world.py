"""The fictional market: organisations, senders, campaigns and the true people with their behaviour."""

from __future__ import annotations

import random
import re
from datetime import date

from rapidfuzz import fuzz

from .vocab import (
    COUNTRIES,
    DEAL_TYPES,
    FIRST_NAMES,
    LAST_NAMES,
    ORG_STEMS,
    ORG_SUFFIX,
    RESEARCH_FOCI,
    TITLES,
)

# Stage counts for the 110 plain deal threads, then 12 planted ambiguous ones (see threads.py).
STAGE_COUNTS = {
    "Leads": 14, "Qualify": 13, "Sign CDA": 12, "Proposal": 12, "Negotiate": 12, "Win": 13, "Lose": 11,
    "Silent": 13, "Old clients": 10,
}
AMBIGUOUS_PLAN = [("revisit_q2", "Qualify")] * 4 + [("cda_not_sent", "Qualify")] * 4 + [("budget_wait", "Proposal")] * 4
T3_STAGES = {"Qualify", "Sign CDA", "Proposal", "Negotiate", "Win", "Old clients"}
# Non-deal archetypes and how many people each has (deal people come from STAGE_COUNTS + AMBIGUOUS_PLAN).
ARCHETYPE_COUNTS = {
    "cold": 54, "hot": 28, "light_reply": 12, "webinar_attendee": 35, "webinar_noshow": 25,
    "chatbot_lead": 12, "conference_new": 12,
}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def build_orgs(rng: random.Random) -> list[dict]:
    kinds = ["academic"] * 45 + ["biotech"] * 40 + ["pharma"] * 15 + ["cro"] * 20
    stems = ORG_STEMS[:]
    rng.shuffle(stems)
    assert len(stems) >= len(kinds), "not enough organisation stems"
    orgs = []
    for i, kind in enumerate(kinds):
        stem = stems[i]
        suffix = rng.choice(ORG_SUFFIX[kind])
        domain = f"{slug(stem)}.example"
        orgs.append({
            "id": f"O{i + 1:03d}", "name": f"{stem} {suffix}", "domain": domain, "alias_domain": None,
            "type": kind, "country": rng.choice(COUNTRIES),
        })
    for org in rng.sample(orgs, 8):  # eight organisations also use a second, known domain
        org["alias_domain"] = f"{slug(org['name'].split()[0])}-group.example"
    return orgs


def build_senders() -> list[dict]:
    return [
        {"id": "elmar", "name": "Elmar", "channel": "outlook", "domains": ["cellarisbio.example"], "daily_cap": 40},
        {"id": "alexa", "name": "Alexa", "channel": "apollo",
         "domains": ["cellaris-sci.example", "cellarisbio-labs.example"], "daily_cap": 120},
        {"id": "amanda", "name": "Amanda", "channel": "instantly",
         "domains": ["cellarisbio-research.example", "cellarisbio-bio.example"], "daily_cap": 120},
    ]


def build_campaigns() -> list[dict]:
    spec = [
        ("seq_ap_1", "apollo", "sequence", "OTI intro: screening teams", "OTI", "alexa"),
        ("seq_ap_2", "apollo", "sequence", "OTI follow-up: GPCR labs", "OTI", "alexa"),
        ("seq_ap_3", "apollo", "sequence", "MICRO-TAG Reagents intro", "MT_REAGENTS", "alexa"),
        ("seq_ap_4", "apollo", "sequence", "MICRO-TAG Services intro", "MT_SERVICES", "alexa"),
        ("ins_1", "instantly", "sequence", "Reagents for kinase profiling", "MT_REAGENTS", "amanda"),
        ("ins_2", "instantly", "sequence", "OTI for ion channel teams", "OTI", "amanda"),
        ("ins_3", "instantly", "sequence", "Contract services overview", "MT_SERVICES", "amanda"),
        ("ses_1", "ses", "blast", "Newsletter: OTI case study", "OTI", "elmar"),
        ("ses_2", "ses", "blast", "Newsletter: reagent update", "MT_REAGENTS", "elmar"),
        ("web_1", "zoom", "webinar", "Webinar: mapping GPCR signalling with OTI", "OTI", "elmar"),
        ("conf_1", "conference", "conference", "Molecular Screening Summit poster session", "OTI", "elmar"),
    ]
    return [{"id": c, "platform": p, "kind": k, "name": n, "topic": t, "owner": o} for c, p, k, n, t, o in spec]


def _unique_person(rng, org_members: dict[str, list[str]], org_id: str, used: set[tuple[str, str]]):
    for _ in range(200):
        first, last = rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES)
        full = f"{first} {last}".lower()
        if (first, last) in used:
            continue
        # No two different people at one organisation may look alike to a fuzzy matcher.
        if all(fuzz.ratio(full, other) < 80 for other in org_members.get(org_id, [])):
            used.add((first, last))
            org_members.setdefault(org_id, []).append(full)
            return first, last
    raise RuntimeError("could not draw a distinct name")


def build_people(rng: random.Random, orgs: list[dict]) -> list[dict]:
    plan: list[tuple[str, dict]] = []
    for stage, n in STAGE_COUNTS.items():
        plan += [("deal", {"stage": stage, "ambiguous": None})] * n
    for kind, stage in AMBIGUOUS_PLAN:
        plan.append(("deal", {"stage": stage, "ambiguous": kind}))
    for arch, n in ARCHETYPE_COUNTS.items():
        plan += [(arch, {})] * n
    rng.shuffle(plan)

    used: set[tuple[str, str]] = set()
    members: dict[str, list[str]] = {}
    people = []
    for i, (arch, extra) in enumerate(plan):
        org = rng.choice(orgs)
        first, last = _unique_person(rng, members, org["id"], used)
        title, seniority = rng.choice(TITLES)
        focus, target = rng.choice(RESEARCH_FOCI)
        people.append({
            "pid": f"P{i + 1:04d}", "first": first, "last": last, "org_id": org["id"], "title": title,
            "seniority": seniority, "focus": focus, "target_class": target,
            "deal_type": rng.choices(DEAL_TYPES, weights=[40, 35, 25])[0],
            "archetype": arch, "stage": extra.get("stage"), "ambiguous": extra.get("ambiguous"),
            "primary_platform": rng.choices(["apollo", "instantly"], weights=[60, 40])[0],
            "flags": set(),
        })
    return people


def email_for(person: dict, org: dict) -> str:
    return f"{slug(person['first'])}.{slug(person['last'])}@{org['domain']}"


def assign_memberships(rng: random.Random, people: list[dict], campaigns: list[dict], as_of: date) -> None:
    """Who is in which campaign, plus the planted safety cases (flags)."""
    by_platform = {p: [c for c in campaigns if c["platform"] == p] for p in ("apollo", "instantly", "ses")}
    t3 = [p for p in people if p["archetype"] == "deal" and p["stage"] in T3_STAGES]
    plain = [p for p in people if p["archetype"] in ("cold", "hot")]
    mid = [p for p in t3 if p["stage"] in ("Qualify", "Sign CDA", "Proposal") and not p["ambiguous"]]
    for p in rng.sample(t3, 10):
        p["flags"].add("t3_in_sequence")
    for p in rng.sample([x for x in mid if "t3_in_sequence" not in x["flags"]], 10):
        p["flags"].add("reply_mid_sequence")
    for p in rng.sample(plain, 10):
        p["flags"].add("double_enrolled")

    for p in people:
        member = {"apollo": [], "instantly": [], "ses": [], "zoom": False, "conference": False, "chatbot": False}
        topic_first = lambda cs, dt=p["deal_type"]: sorted(cs, key=lambda c: (c["topic"] != dt, c["id"]))
        main = p["primary_platform"]
        member[main] = [topic_first(by_platform[main])[0]["id"]]
        if rng.random() < 0.25 and len(by_platform[main]) > 1:
            member[main].append(topic_first(by_platform[main])[1]["id"])
        if "double_enrolled" in p["flags"]:
            other = "instantly" if main == "apollo" else "apollo"
            member[other] = [topic_first(by_platform[other])[0]["id"]]
        if p["archetype"] in ("webinar_attendee", "webinar_noshow"):
            member["zoom"] = True
        if p["archetype"] == "conference_new":
            member["conference"] = True
        if p["archetype"] == "chatbot_lead":
            member["chatbot"] = True
        if rng.random() < 0.7 or p["archetype"] in ("hot", "light_reply"):
            member["ses"] = [rng.choice(by_platform["ses"])["id"]]
        if p["archetype"] in ("webinar_attendee", "webinar_noshow", "chatbot_lead"):
            member[main] = member[main] if rng.random() < 0.5 else []
        if p["archetype"] == "conference_new":  # genuinely new contacts: seen nowhere else
            member.update({"apollo": [], "instantly": [], "ses": []})
        p["member"] = member
