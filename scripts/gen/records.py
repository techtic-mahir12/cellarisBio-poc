"""Raw platform records per person, with the planted duplicate cases and the identity ground truth."""

from __future__ import annotations

import random

from rapidfuzz import fuzz

from .world import email_for, slug

PLATFORMS = ("apollo", "instantly", "ses", "zoom", "conference", "chatbot", "outlook")


def _name_variant(rng: random.Random, first: str) -> str | None:
    """A one-character change that a fuzzy matcher should still treat as the same name."""
    if len(first) < 8:
        return None
    i = rng.randint(2, len(first) - 3)
    swap = {"a": "e", "e": "a", "i": "y", "y": "i", "o": "a", "u": "o"}.get(first[i], None)
    if swap is None:
        return first[:i] + first[i + 1:]  # drop a letter
    return first[:i] + swap + first[i + 1:]


def build_records(rng: random.Random, people: list[dict], orgs: list[dict]) -> tuple[list[dict], dict]:
    org = {o["id"]: o for o in orgs}
    # --- same name, different person (D5): five people take another person's name at another org and focus.
    pool = [p for p in people if p["archetype"] not in ("conference_new",)]
    rng.shuffle(pool)
    renamed: list[tuple[str, str]] = []
    for a in pool:
        if len(renamed) >= 5:
            break
        b = next((x for x in pool if x["org_id"] != a["org_id"] and x["focus"] != a["focus"]
                  and x["pid"] not in {r for pair in renamed for r in pair} and a["pid"] not in
                  {r for pair in renamed for r in pair} and (x["first"], x["last"]) != (a["first"], a["last"])), None)
        if b is None:
            continue
        b["first"], b["last"] = a["first"], a["last"]
        renamed.append((a["pid"], b["pid"]))
    for p in people:
        p["email"] = email_for(p, org[p["org_id"]])

    def platforms_of(p: dict) -> list[str]:
        out = [x for x in ("apollo", "instantly", "ses") if p["member"][x]]
        out += [x for x in ("zoom", "conference", "chatbot") if p["member"][x]]
        if p["archetype"] == "deal":
            out.append("outlook")
        return out

    multi = [p for p in people if len([x for x in platforms_of(p) if x != "outlook"]) >= 2
             and p["pid"] not in {r for pair in renamed for r in pair}]
    rng.shuffle(multi)
    alias_first = [p for p in multi if org[p["org_id"]]["alias_domain"]]
    plant: dict[str, str] = {}  # pid -> merge class
    for p in alias_first[:10]:
        plant[p["pid"]] = "alias_domain"
    rest = [p for p in multi if p["pid"] not in plant]
    for p in rest[:15]:
        plant[p["pid"]] = "case"
    for p in rest[15:30]:
        plant[p["pid"]] = "plus_tag"
    fuzzy_pids: list[str] = []
    for p in rest[30:]:
        if len(fuzzy_pids) >= 15:
            break
        v = _name_variant(rng, p["first"])
        if v and fuzz.ratio(f"{v} {p['last']}".lower(), f"{p['first']} {p['last']}".lower()) >= 94:
            plant[p["pid"]] = "fuzzy_name"
            fuzzy_pids.append(p["pid"])
    jobs = [p for p in rest[30:] if p["pid"] not in plant and p["archetype"] in ("cold", "hot", "light_reply")][:5]
    for p in jobs:
        plant[p["pid"]] = "job_change"

    records: list[dict] = []
    for p in people:
        plats = platforms_of(p)
        non_outlook = [x for x in plats if x != "outlook"]
        for idx, platform in enumerate(plats):
            cls = "exact"
            email, first, last, org_row = p["email"], p["first"], p["last"], org[p["org_id"]]
            second = idx == len(non_outlook) - 1 and len(non_outlook) >= 2 and platform != "outlook"
            kind = plant.get(p["pid"])
            if second and kind == "case":
                email, cls = email.upper().replace("@", "@", 1), "exact"
                email = email[0].upper() + email[1:].lower() if rng.random() < 0.5 else email.upper()
            elif second and kind == "plus_tag":
                local, dom = email.split("@")
                email, cls = f"{local}+{platform}@{dom}", "alias"
            elif second and kind == "alias_domain":
                local, _ = email.split("@")
                email, cls = f"{local}@{org_row['alias_domain']}", "alias"
            elif second and kind == "fuzzy_name":
                first = _name_variant(rng, first) or first
                email, cls = f"{slug(first)}.{slug(last)}@{org_row['domain']}", "fuzzy"
            elif second and kind == "job_change":
                new_org = next(o for o in orgs if o["id"] != org_row["id"] and o["alias_domain"] is None)
                org_row = new_org
                email, cls = f"{slug(first)}.{slug(last)}@{new_org['domain']}", "job_change"
            records.append({
                "platform": platform, "pid": p["pid"], "email": email, "first": first, "last": last,
                "title": p["title"], "org": org_row["name"], "org_domain": org_row["domain"],
                "focus": p["focus"], "merge_class": cls,
            })
    for i, r in enumerate(records):
        r["raw_id"] = f"R{i + 1:05d}"
        r["external_id"] = f"{r['platform'][:3]}_{i + 1:05d}"
    meta = {"renamed_pairs": renamed, "planted": plant}
    return records, meta
