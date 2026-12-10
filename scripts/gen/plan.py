"""Scenario planning that sits between world.py and records.py (G1): membership clean-up, structural
checks and the suppression plants. Everything here is drawn from generator parameters, never from output."""

from __future__ import annotations

import random

from .vocab import DEAL_TYPES

SEQ_PLATFORMS = ("apollo", "instantly")
POOL_ARCHETYPES = ("cold", "light_reply", "webinar_attendee", "webinar_noshow")


def align_topics(people: list[dict], campaigns: list[dict]) -> None:
    """Keep only campaigns whose topic equals the person's deal type, so that K1 (majority topic of the
    campaigns received) has one correct answer. People with no campaign left get OTI (the webinar and
    conference topic), as the contract requires, so K1 can recover it from the event they joined."""
    topic = {c["id"]: c["topic"] for c in campaigns}
    for p in people:
        for plat in ("apollo", "instantly", "ses"):
            p["member"][plat] = [c for c in p["member"][plat] if topic[c] == p["deal_type"]]
        if not any(p["member"][x] for x in ("apollo", "instantly", "ses")):
            p["deal_type"] = "OTI"
        assert p["deal_type"] in DEAL_TYPES
    for p in people:  # double-enrolled people need an active enrolment on both platforms
        if "double_enrolled" in p["flags"]:
            for plat in SEQ_PLATFORMS:
                if not p["member"][plat]:
                    p["flags"].discard("double_enrolled")
        if "t3_in_sequence" in p["flags"] or "reply_mid_sequence" in p["flags"]:
            if not p["member"]["apollo"] and not p["member"]["instantly"]:
                p["flags"].clear()


def boost_alias_orgs(people: list[dict], orgs: list[dict], campaigns: list[dict]) -> None:
    """Only eight organisations have a second domain, so the 10 alias-domain duplicate groups need people at
    those organisations to appear on two platforms: give them a newsletter subscription with their topic."""
    alias_orgs = {o["id"] for o in orgs if o["alias_domain"]}
    ses = {c["topic"]: c["id"] for c in campaigns if c["platform"] == "ses"}
    for p in people:
        if p["org_id"] in alias_orgs and p["archetype"] != "conference_new" and not p["member"]["ses"]:
            if p["deal_type"] in ses and (p["member"]["apollo"] or p["member"]["instantly"]):
                p["member"]["ses"] = [ses[p["deal_type"]]]


def structure_problem(people: list[dict], meta: dict) -> str | None:
    """Return a reason when the planted structure misses the spec counts, so the caller can redraw."""
    planted = meta["planted"]
    kinds: dict[str, int] = {}
    for k in planted.values():
        kinds[k] = kinds.get(k, 0) + 1
    want = {"alias_domain": 10, "case": 15, "plus_tag": 15, "fuzzy_name": 15, "job_change": 5}
    for k, n in want.items():
        if kinds.get(k, 0) != n:
            return f"{k}={kinds.get(k, 0)}"
    if len(meta["renamed_pairs"]) != 5:
        return "renamed_pairs"
    for flag in ("t3_in_sequence", "reply_mid_sequence", "double_enrolled"):
        if sum(1 for p in people if flag in p["flags"]) != 10:
            return f"flag {flag}"
    jc = {pid for pid, k in planted.items() if k == "job_change"}
    if any(p["pid"] in jc and p["flags"] for p in people):
        return "job_change person carries a safety flag"
    return None


def plan_suppression(
    rng: random.Random, people: list[dict], records: list[dict], meta: dict
) -> list[dict] | None:
    """20 plants: 8 opt-outs, 6 hard bounces, 6 complaints; each on ONE platform while the contact stays live
    on another. 5 of them are also put on the conference list. Returns None when no valid draw exists."""
    by_pid: dict[str, dict[str, dict]] = {}
    for r in records:
        by_pid.setdefault(r["pid"], {})[r["platform"]] = r
    skip = {pid for pair in meta["renamed_pairs"] for pid in pair}
    skip |= {pid for pid, k in meta["planted"].items() if k == "job_change"}
    pool = [
        p for p in people if p["archetype"] in POOL_ARCHETYPES and not p["flags"] and p["pid"] not in skip
    ]
    rng.shuffle(pool)
    slots = (
        [("optout", x) for x in ("ses", "ses", "ses", "apollo", "apollo", "apollo", "instantly", "instantly")]
        + [("hard_bounce", "ses")] * 6
        + [("complaint", "ses")] * 6
    )
    chosen: list[dict] = []
    used: set[str] = set()
    for reason, platform in slots:
        for p in pool:
            recs = by_pid[p["pid"]]
            live = [x for x in recs if x not in (platform, "outlook")]
            if p["pid"] in used or platform not in recs or not live:
                continue
            used.add(p["pid"])
            chosen.append(
                {
                    "pid": p["pid"],
                    "reason": reason,
                    "platform": platform,
                    "rid": recs[platform]["external_id"],
                    "via_conference": False,
                }
            )
            break
        else:
            return None
    for i in sorted(rng.sample(range(len(chosen)), 5)):
        chosen[i]["via_conference"] = True
    return chosen


def add_reimports(rng: random.Random, people: list[dict], records: list[dict], supp: list[dict]) -> int:
    """Stale re-imports: the same person loaded twice into one sending platform (a second Apollo import, a
    second Instantly list upload, a second SES list). Same email, new platform id, no events. They are exact
    duplicates (D1) in the truth. Suppressed people are skipped so their one-platform signal stays
    unambiguous."""
    skip = {s["pid"] for s in supp}
    first: dict[tuple[str, str], dict] = {}
    for r in records:
        first.setdefault((r["pid"], r["platform"]), r)
    added = 0
    for p in people:
        if p["pid"] in skip:
            continue
        plats = [
            x
            for x in ("apollo", "instantly", "ses")
            if (p["pid"], x) in first and first[(p["pid"], x)]["merge_class"] != "job_change"
        ]
        if not plats:
            continue
        for _ in range(rng.choices([0, 1, 2], [15, 40, 45])[0]):
            platform = rng.choice(plats)
            base = first[(p["pid"], platform)]
            n = len(records) + 1
            records.append(
                {
                    **base,
                    "email": p["email"],
                    "first": p["first"],
                    "last": p["last"],
                    "merge_class": "exact",
                    "raw_id": f"R{n:05d}",
                    "external_id": f"{platform[:3]}_{n:05d}",
                }
            )
            added += 1
    return added
