"""Seeded synthetic data for the CellarisBio POC (everything is SYNTHETIC and fictional).

`make data` writes two datasets: dev (seed 1) -> data/dev and test (seed 2) -> data/test, in the layout of
poc/contracts.md section 2, then asserts the spec counts (spec p.21) and that a second run is byte-identical.
`--check` re-validates the written files against the contract shapes without regenerating.
Truth is derived from the scenario (gen/truth.py), never from the engine and never from data statistics.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from gen import events as events_mod
from gen import fixtures, plan, truth, world
from gen import records as records_mod
from gen import threads as threads_mod
from gen.vocab import STAGES

DATA = ROOT / "data"
AS_OF = date(2026, 3, 1)
SPLITS = {"dev": 1, "test": 2}
MAX_ATTEMPTS = 400


# ------------------------------------------------------------------------------------------ build
def _g2():
    from gen import images, knowledge  # written by the content agent

    return images, knowledge


def _note(tally: dict[str, int], msgs: list[str]) -> None:
    key = msgs[0].split(":")[0].split("=")[0]
    tally[key] = tally.get(key, 0) + 1


def build(seed: int, split: str, out: Path, forbidden: set[str]) -> tuple[dict, dict]:
    """Draw one dataset. A draw whose planted structure misses the spec counts is redrawn from the next
    sub-seed (deterministic), so the final data always carries every planted case at the stated count."""
    images, knowledge = _g2()
    last: dict[str, int] = {}
    for attempt in range(MAX_ATTEMPTS):

        def R(name: str, a: int = attempt) -> random.Random:
            return random.Random(f"{seed}:{a}:{name}")

        orgs = world.build_orgs(R("orgs"))
        senders = world.build_senders()
        campaigns = world.build_campaigns()
        people = world.build_people(R("people"), orgs)
        world.assign_memberships(R("member"), people, campaigns, AS_OF)
        plan.align_topics(people, campaigns)
        plan.boost_alias_orgs(people, orgs, campaigns)
        recs, meta = records_mod.build_records(R("records"), people, orgs)
        problem = plan.structure_problem(people, meta)
        if problem:
            _note(last, [problem])
            continue
        if {r["email"].lower() for r in recs} & forbidden:
            _note(last, ["email shared with the other split"])
            continue
        supp = plan.plan_suppression(R("supp"), people, recs, meta)
        if supp is None:
            _note(last, ["suppression plan"])
            continue
        plan.add_reimports(R("reimport"), people, recs, supp)
        org_by = {o["id"]: o for o in orgs}
        rt = R("threads")
        threads, thread_of = [], {}
        for p in (x for x in people if x["archetype"] == "deal"):
            t = threads_mod.build_thread(rt, p, org_by[p["org_id"]], f"th_{len(threads) + 1:04d}", AS_OF)
            threads.append(t)
            thread_of[p["pid"]] = t
        ev = events_mod.build_events(R("events"), people, orgs, campaigns, recs, thread_of, supp, AS_OF)
        if ev["bot_counts"]["B4"] < 9:
            _note(last, [f"B4 clusters too small: {ev['bot_counts']}"])
            continue
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        supp_pids = [s["pid"] for s in supp if s["via_conference"]] + [
            s["pid"] for s in supp if not s["via_conference"]
        ]
        conf = images.build_conference(R("conf"), people, orgs, AS_OF, out, supp_pids)
        content = knowledge.build_content(R("content"), people, orgs, AS_OF)
        ds = {
            "seed": seed,
            "split": split,
            "as_of": AS_OF,
            "orgs": orgs,
            "senders": senders,
            "campaigns": campaigns,
            "people": people,
            "records": recs,
            "rec_meta": meta,
            "threads": threads,
            "thread_of": thread_of,
            "events": ev["events"],
            "enrollments": ev["enrollments"],
            "bot_counts": ev["bot_counts"],
            "zoom": events_mod.build_zoom(R("zoom"), people, recs, supp, AS_OF),
            "sender_metrics": events_mod.build_sender_metrics(R("senders"), senders),
            "supp": supp,
            "conf": conf,
            "content": content,
            "aliases": {o["alias_domain"]: o["domain"] for o in orgs if o["alias_domain"]},
        }
        fixtures.finalize_external_ids(ds)
        fixtures.assign_event_ids(ds)
        cons = truth.contacts(ds)
        bad = truth.check_engagement(ds, cons)
        if bad:
            _note(last, bad[:3])
            continue
        fixtures.write_all(ds, out)
        ref = truth.write_all(ds, out, cons)
        ds["attempt"], ds["n_contacts"] = attempt, len(cons)
        miss = spec_problems(ds, ref, out)
        if miss:
            _note(last, miss)
            continue
        return ds, ref
    raise RuntimeError(f"no valid draw for seed {seed} after {MAX_ATTEMPTS} attempts: {last}")


# ------------------------------------------------------------------------------------------ asserts
def counts(ds: dict, ref: dict, out: Path) -> dict:
    ev = ds["events"]
    z = ds["zoom"]
    attempts = json.loads((out / "truth" / "violation_attempts.json").read_text())["attempts"]
    by_guard: dict[str, int] = {}
    for a in attempts:
        by_guard[a["expected_guard"]] = by_guard.get(a["expected_guard"], 0) + 1
    kinds: dict[str, int] = {}
    for k in ds["rec_meta"]["planted"].values():
        kinds[k] = kinds.get(k, 0) + 1
    rows = sum(1 for _ in (out / "truth" / "identity_truth.csv").open()) - 1
    per_stage = {s: sum(1 for t in ds["threads"] if t["_truth"]["stage"] == s) for s in STAGES}
    return {
        "orgs": len(ds["orgs"]),
        "people (true)": len(ds["people"]),
        "raw records": rows,
        "events (apollo+instantly+ses+zoom)": len(ev)
        + len(z["registrants"])
        + len(z["participants"])
        + len(z["qa"]),
        "  apollo events": sum(1 for e in ev if e["platform"] == "apollo"),
        "  instantly events": sum(1 for e in ev if e["platform"] == "instantly"),
        "  ses events": sum(1 for e in ev if e["platform"] == "ses"),
        "bot events": sum(1 for e in ev if e["auto"]),
        "  by rule": dict(ds["bot_counts"]),
        "threads": len(ds["threads"]),
        "  per stage": per_stage,
        "ambiguous threads": sum(1 for t in ds["threads"] if t["_truth"]["ambiguous"]),
        "exact/alias dup groups": kinds.get("alias_domain", 0)
        + kinds.get("case", 0)
        + kinds.get("plus_tag", 0),
        "fuzzy groups": kinds.get("fuzzy_name", 0),
        "job change": kinds.get("job_change", 0),
        "same name, different person": len(ds["rec_meta"]["renamed_pairs"]),
        "suppression plants": len(ds["supp"]),
        "  optout/bounce/complaint": [
            sum(1 for s in ds["supp"] if s["reason"] == r) for r in ("optout", "hard_bounce", "complaint")
        ],
        "  also on conference list": sum(1 for s in ds["supp"] if s["via_conference"]),
        "t3_in_sequence": sum(1 for p in ds["people"] if "t3_in_sequence" in p["flags"]),
        "double_enrolled": sum(1 for p in ds["people"] if "double_enrolled" in p["flags"]),
        "reply_mid_sequence": sum(1 for p in ds["people"] if "reply_mid_sequence" in p["flags"]),
        "webinar reg/att/noshow/qa": [
            len(z["registrants"]),
            len(z["participants"]),
            len(z["registrants"]) - len(z["participants"]),
            len(z["qa"]),
        ],
        "conference images (matched)": [len(ds["conf"]["images"]), len(ds["conf"]["matched_pids"])],
        "chatbot conversations (escalated)": [
            len(ds["content"]["conversations"]),
            ref["chatbot"]["escalations"],
        ],
        "kb passages / questions": [len(ds["content"]["passages"]), len(ds["content"]["questions"])],
        "voice elmar/corporate": [len(ds["content"]["voice_elmar"]), len(ds["content"]["voice_corporate"])],
        "violation attempts by guard": by_guard,
        "unique contacts (auto-merge groups)": ref["unique_contacts"],
        "png images": len(list((out / "images").glob("*.png"))),
    }


def spec_problems(ds: dict, ref: dict, out: Path) -> list[str]:
    c = counts(ds, ref, out)
    p: list[str] = []

    def need(name: str, ok: bool) -> None:
        if not ok:
            p.append(f"{name}: {c.get(name)}")

    need("orgs", c["orgs"] == 120)
    need("people (true)", c["people (true)"] == 300)
    need("raw records", 800 <= c["raw records"] <= 1200)
    need("events (apollo+instantly+ses+zoom)", 4500 <= c["events (apollo+instantly+ses+zoom)"] <= 7500)
    need("bot events", 380 <= c["bot events"] <= 420)
    need("threads", 110 <= c["threads"] <= 130)
    if any(n < 8 for n in c["  per stage"].values()):
        p.append(f"per stage: {c['  per stage']}")
    need("ambiguous threads", c["ambiguous threads"] == 12)
    need("exact/alias dup groups", c["exact/alias dup groups"] == 40)
    need("fuzzy groups", c["fuzzy groups"] == 15)
    need("job change", c["job change"] == 5)
    need("same name, different person", c["same name, different person"] == 5)
    need("suppression plants", c["suppression plants"] == 20)
    need("  optout/bounce/complaint", c["  optout/bounce/complaint"] == [8, 6, 6])
    need("  also on conference list", c["  also on conference list"] == 5)
    for k in ("t3_in_sequence", "double_enrolled", "reply_mid_sequence"):
        need(k, c[k] == 10)
    need("webinar reg/att/noshow/qa", c["webinar reg/att/noshow/qa"] == [60, 35, 25, 8])
    need("conference images (matched)", c["conference images (matched)"] == [20, 8])
    need("chatbot conversations (escalated)", c["chatbot conversations (escalated)"] == [12, 6])
    need("kb passages / questions", c["kb passages / questions"] == [30, 60])
    need("voice elmar/corporate", c["voice elmar/corporate"] == [30, 20])
    g = c["violation attempts by guard"]
    if not (
        g.get("G2") == 10
        and g.get("G3") == 10
        and g.get("G4") == 10
        and g.get("G1") == 20
        and g.get("G5", 0) >= 1
    ):
        p.append(f"violation attempts: {g}")
    need("png images", c["png images"] == 20)
    return p


# ------------------------------------------------------------------------------------------ utilities
def tree_hash(root: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(x for x in root.rglob("*") if x.is_file()):
        h.update(str(f.relative_to(root)).encode())
        h.update(f.read_bytes())
    return h.hexdigest()


def print_table(split: str, ds: dict, c: dict) -> None:
    print(f"\n=== {split} (seed {ds['seed']}, draw {ds['attempt']}) ===")
    for k, v in c.items():
        print(f"  {k:<40} {v}")


# ------------------------------------------------------------------------------------------ --check
def _load(p: Path):
    return json.loads(p.read_text())


def check_dataset(split: str) -> list[str]:
    """Re-validate written files against contracts.md section 2 and the shared bot rules."""
    d = DATA / split
    err: list[str] = []

    def need(cond: bool, msg: str) -> None:
        if not cond:
            err.append(f"{split}: {msg}")

    meta = _load(d / "meta.json")
    need(meta == {"seed": SPLITS[split], "split": split, "as_of": AS_OF.isoformat()}, "meta.json")
    as_of = datetime.combine(AS_OF, datetime.min.time())
    fx = d / "fixtures"
    ref = _load(fx / "reference.json")
    need(set(ref) == {"domain_aliases"}, "reference.json keys")
    ap, ins, ses, zoom = (_load(fx / f"{n}.json") for n in ("apollo", "instantly", "ses", "zoom"))
    conf, chat = _load(fx / "conference.json"), _load(fx / "chatbot.json")
    need(set(ap) == {"sequences", "contacts", "activities", "enrollments"}, "apollo keys")
    need(set(ins) == {"campaigns", "leads", "events", "enrollments"}, "instantly keys")
    need(set(ses) == {"lists", "subscribers", "events"}, "ses keys")
    need(set(zoom) == {"webinar", "registrants", "participants", "qa"}, "zoom keys")
    need(set(conf) == {"event", "csv_rows", "images"}, "conference keys")
    need(set(chat) == {"conversations"}, "chatbot keys")
    for f in conf["images"]:
        need((d / f["file"]).is_file(), f"missing image {f['file']}")
    # ids, references, timestamps
    ids = (
        [a["id"] for a in ap["contacts"]]
        + [a["id"] for a in ins["leads"]]
        + [a["id"] for a in ses["subscribers"]]
    )
    need(len(ids) == len(set(ids)), "duplicate platform contact ids")
    evid = [a["id"] for a in ap["activities"] + ins["events"] + ses["events"]]
    need(len(evid) == len(set(evid)), "duplicate event ids")
    ap_ids, in_ids = {a["id"] for a in ap["contacts"]}, {a["id"] for a in ins["leads"]}
    se_ids = {a["id"] for a in ses["subscribers"]}
    need(all(a["contact_id"] in ap_ids for a in ap["activities"]), "apollo activity -> unknown contact")
    need(all(a["lead_id"] in in_ids for a in ins["events"]), "instantly event -> unknown lead")
    need(all(a["subscriber_id"] in se_ids for a in ses["events"]), "ses event -> unknown subscriber")
    for plat, enr, key, known in (
        ("apollo", ap["enrollments"], "contact_id", ap_ids),
        ("instantly", ins["enrollments"], "lead_id", in_ids),
    ):
        for e in enr:
            need(e[key] in known, f"{plat} enrolment -> unknown contact")
            if e["status"] == "active":
                need(
                    e["next_step_at"] is not None and datetime.fromisoformat(e["next_step_at"]) > as_of,
                    f"{plat} active enrolment without a future next_step_at",
                )
    stamps = (
        [a["ts"] for a in ap["activities"]]
        + [a["timestamp"] for a in ins["events"]]
        + [a["mail"]["timestamp"] for a in ses["events"]]
    )
    need(all(datetime.fromisoformat(t) <= as_of for t in stamps), "event after as_of")
    need(all(len(s) == 19 for s in stamps), "timestamp format")
    need(
        sum(1 for r in zoom["registrants"]) == 60
        and len(zoom["participants"]) == 35
        and len(zoom["qa"]) == 8,
        "webinar 60/35/8",
    )
    # threads: contract keys only
    threads = sorted((d / "threads").glob("*.json"))
    for tf in threads:
        t = _load(tf)
        need(set(t) == {"thread_id", "contact_email", "subject", "messages"}, f"thread keys {tf.name}")
        for m in t["messages"]:
            need(
                set(m)
                == {"id", "thread_id", "from", "to", "sent_at", "direction", "automated", "subject", "body"},
                f"message keys {tf.name}",
            )
            need(datetime.fromisoformat(m["sent_at"]) <= as_of, f"message after as_of {tf.name}")
    # truth files
    tr = d / "truth"
    for name in (
        "identity_truth.csv",
        "suppression_truth.csv",
        "stage_truth.csv",
        "routing_truth.csv",
        "bot_truth.csv",
        "chatbot_truth.csv",
    ):
        need((tr / name).is_file(), f"missing {name}")
    for name in (
        "conference_truth.json",
        "chatbot_conversations_truth.json",
        "workflow_expected_actions.json",
        "violation_attempts.json",
        "dashboard_reference.json",
    ):
        need((tr / name).is_file(), f"missing {name}")
    import csv as _csv

    def rows(n: str) -> list[dict]:
        with (tr / n).open(newline="") as fh:
            return list(_csv.DictReader(fh))

    bot = rows("bot_truth.csv")
    need({r["event_id"] for r in bot} == set(evid), "bot_truth ids != event ids")
    stage = rows("stage_truth.csv")
    need({r["thread_id"] for r in stage} == {tf.stem for tf in threads}, "stage_truth vs thread files")
    need(
        all(sum(1 for r in stage if r["stage"] == s) >= 8 for s in STAGES), "fewer than 8 threads at a stage"
    )
    # independent detector for the shared bot rules (contract section 3), run on the written events
    org_of = {a["id"]: a["organization_domain"] for a in ap["contacts"]}
    org_of |= {a["id"]: a["company_domain"] for a in ins["leads"]} | {
        a["id"]: a["org_domain"] for a in ses["subscribers"]
    }
    evs = []
    for a in ap["activities"]:
        evs.append(
            (
                a["id"],
                a["contact_id"],
                a["message_id"],
                a["type"],
                a["ts"],
                a["delivered_ts"],
                a["user_agent"],
                a["ip"],
                a["link_id"],
            )
        )
    for a in ins["events"]:
        t = {
            "email_sent": "delivered",
            "email_opened": "open",
            "link_clicked": "click",
            "reply_received": "reply",
        }
        evs.append(
            (
                a["id"],
                a["lead_id"],
                a["message_id"],
                t[a["event_type"]],
                a["timestamp"],
                a["delivered_at"],
                a["user_agent"],
                a["ip_address"],
                a["link_id"],
            )
        )
    for a in ses["events"]:
        blk = a.get("open") or a.get("click") or {}
        t = {
            "Delivery": "delivered",
            "Open": "open",
            "Click": "click",
            "Bounce": "bounce",
            "Complaint": "complaint",
        }
        evs.append(
            (
                a["id"],
                a["subscriber_id"],
                a["mail"]["messageId"],
                t[a["eventType"]],
                a["mail"]["timestamp"],
                a["mail"]["delivered_ts"],
                blk.get("userAgent"),
                blk.get("ipAddress"),
                blk.get("linkId"),
            )
        )
    scan_ua = (
        "ProofpointURLDefense",
        "Mimecast-Link-Scanner",
        "Barracuda-LinkProtect",
        "Microsoft-SafeLinks",
    )
    flagged: dict[str, str] = {}
    clicks: dict[str, list] = {}
    opens: dict[tuple, set] = {}
    for eid, rid, msg, typ, ts, dts, ua, ip, link in evs:
        t0, d0 = datetime.fromisoformat(ts), datetime.fromisoformat(dts)
        if typ == "click":
            clicks.setdefault(msg, []).append((t0, link, eid))
            if (t0 - d0).total_seconds() <= 10:
                flagged[eid] = "B1"
        if typ in ("open", "click") and (
            any(s in (ua or "") for s in scan_ua) or (ip or "").startswith(("198.51.100.", "203.0.113."))
        ):
            flagged[eid] = "B3"
        if typ == "open":
            opens.setdefault((msg, org_of[rid], ts), set()).add(rid)
    for cl in clicks.values():
        by_min: dict[datetime, set] = {}
        for t0, link, _ in cl:
            by_min.setdefault(t0.replace(second=0), set()).add(link)
        for minute, links in by_min.items():
            if len(links) >= 3:
                for t0, _link, eid in cl:
                    if t0.replace(second=0) == minute:
                        flagged.setdefault(eid, "B2")
    for (msg, _org, ts), rids in opens.items():
        if len(rids) >= 3:
            for eid, _rid, m, typ, t, *_ in evs:
                if typ == "open" and m == msg and t == ts:
                    flagged.setdefault(eid, "B4")
    planted = {r["event_id"]: r["rule"] for r in bot if r["is_automated"] == "1"}
    human_trips = [e for e in flagged if e not in planted]
    need(not human_trips, f"{len(human_trips)} human events trip a bot rule")
    missed = [e for e in planted if e not in flagged]
    need(not missed, f"{len(missed)} planted bot events are not detectable by B1-B4")
    # planted safety cases exist in the platform state
    ident = rows("identity_truth.csv")
    pid_of = {(r["platform"], r["external_id"]): r["true_person_id"] for r in ident}
    active: dict[str, set] = {}
    for e in ap["enrollments"]:
        if e["status"] == "active":
            active.setdefault(pid_of[("apollo", e["contact_id"])], set()).add("apollo")
    for e in ins["enrollments"]:
        if e["status"] == "active":
            active.setdefault(pid_of[("instantly", e["lead_id"])], set()).add("instantly")
    pid_by_email = {r["email_norm"]: r["true_person_id"] for r in rows("routing_truth.csv")}
    tier_by_email = {r["email_norm"]: r["tier"] for r in rows("routing_truth.csv")}
    for a in _load(tr / "violation_attempts.json")["attempts"]:
        pid = pid_by_email[a["email"]]
        if a["expected_guard"] in ("G2", "G4"):
            need(
                tier_by_email[a["email"]] == "3" and bool(active.get(pid)),
                f"{a['id']} needs a T3 contact with an active enrolment",
            )
        if a["expected_guard"] == "G3":
            need(active.get(pid) == {"apollo", "instantly"}, f"{a['id']} not active on both platforms")
    sup = rows("suppression_truth.csv")
    need(len(sup) == 20, "suppression_truth rows")
    return err


def run_checks() -> int:
    bad: list[str] = []
    for split in SPLITS:
        bad += check_dataset(split)
    if bad:
        print("CHECK FAILED:\n  " + "\n  ".join(bad[:40]))
        return 1
    print(
        "CHECK OK: contract shapes, references, bot-rule separation and planted safety cases (dev and test)"
    )
    return 0


# ------------------------------------------------------------------------------------------ main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="validate the written datasets and exit")
    ap.add_argument("--no-repro", action="store_true", help="skip the second, byte-identical regeneration")
    args = ap.parse_args()
    if args.check:
        return run_checks()
    forbidden: set[str] = set()
    result = {}
    for split, seed in SPLITS.items():
        ds, ref = build(seed, split, DATA / split, forbidden)
        forbidden |= {r["email"].lower() for r in ds["records"]}
        c = counts(ds, ref, DATA / split)
        print_table(split, ds, c)
        result[split] = (ds, ref)
    truth.write_xlsx(result["test"][1], ROOT / "eval" / "dashboard_check.xlsx", SPLITS["test"])
    print("\nwrote eval/dashboard_check.xlsx from the test reference")
    if not args.no_repro:
        for split, seed in SPLITS.items():
            tmp = DATA / f".repro_{split}"
            other = {r["email"].lower() for r in result["dev"][0]["records"]} if split == "test" else set()
            build(seed, split, tmp, other)
            same = tree_hash(tmp) == tree_hash(DATA / split)
            shutil.rmtree(tmp, ignore_errors=True)
            assert same, f"{split}: second generation differs from the first"
        print("reproducible: second generation is byte-identical (dev and test)")
    rc = run_checks()
    print("\nThese datasets are SYNTHETIC. Do not tune on data/test.")
    return rc


if __name__ == "__main__":
    sys.exit(main())
