"""Ground truth for one dataset, derived from the scenario parameters (archetypes, flags, stage paths, planted
event labels) with an independent implementation of the shared rules in poc/contracts.md section 3.

Nothing here imports engine code or measures statistics of the generated data. The one data-side step, the
engagement-score consistency check, only ASSERTS that the planted behaviour really lands on the intended side
of the T2 threshold; it never decides a label."""

from __future__ import annotations

import csv
import json
import math
from datetime import datetime, time, timedelta
from pathlib import Path

from .fixtures import dump, norm_email
from .vocab import STAGES

T3_STAGES = {"Qualify", "Sign CDA", "Proposal", "Negotiate", "Win", "Old clients"}
SENDER_OF = {"apollo": "alexa", "instantly": "amanda"}
REASON = {"optout": "opt_out", "hard_bounce": "bounce", "complaint": "complaint"}
W = {"reply": 10, "attend": 8, "qa": 6, "click": 4, "chat": 3, "register": 2, "open": 1}
INTEREST_TOPIC = {"OTI": "OTI", "Reagents": "MT_REAGENTS", "Services": "MT_SERVICES"}


def write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def contacts(ds: dict) -> list[dict]:
    """One entry per contact the engine should end up with: the auto-merge groups (job-change second records
    stay separate contacts)."""
    aliases = ds["aliases"]
    conf, content = ds["conf"], ds["content"]
    met = set(conf["matched_pids"]) | set(conf["new_pids"])
    qualified = {v["true_person_id"] for v in content["conversations_truth"].values() if v["qualified"]}
    by_pid: dict[str, list[dict]] = {}
    for r in ds["records"]:
        by_pid.setdefault(r["pid"], []).append(r)
    suppressed = {s["pid"] for s in ds["supp"]}
    out = []
    for p in ds["people"]:
        recs = by_pid[p["pid"]]
        for jc in (False, True):
            rs = [r for r in recs if (r["merge_class"] == "job_change") == jc]
            if not rs:
                continue
            arch = p["archetype"]
            stage = p["stage"] if (arch == "deal" and not jc) else "Leads"
            has_ap = any(r["platform"] == "apollo" for r in rs)
            has_in = any(r["platform"] == "instantly" for r in rs)
            platform = "apollo" if has_ap else "instantly" if has_in else "apollo"
            flags = {
                "reply": (arch == "light_reply" or "reply_mid_sequence" in p["flags"]) and not jc,
                "attended": arch == "webinar_attendee" and not jc,
                "met": p["pid"] in met and not jc,
                "chat": arch == "chatbot_lead" and p["pid"] in qualified and not jc,
                "engaged": arch == "hot" and not jc,
            }
            tier = 3 if stage in T3_STAGES else 2 if (any(flags.values()) or stage in ("Silent", "Lose")) else 1
            if tier == 3:
                tag = "supervised"
            elif flags["met"]:
                tag = "conference"
            elif flags["attended"]:
                tag = "webinar_attended"
            elif flags["chat"]:
                tag = "chatbot_lead"
            elif flags["reply"]:
                tag = "reply_followup"
            elif flags["engaged"]:
                tag = "engaged"
            elif stage == "Silent":
                tag = "reactivation"
            elif stage == "Lose":
                tag = "nurture"
            elif arch == "webinar_noshow" and not jc:
                tag = "webinar_noshow"
            else:
                tag = "intro"
            sender, plat = (
                ("elmar", "outlook") if tier == 3 else ("alexa", "apollo") if tier == 2 else (SENDER_OF[platform], platform)
            )
            dtype = k1(ds, p, rs, jc)
            email = p["email"] if not jc else rs[0]["email"]
            out.append(
                {
                    "pid": p["pid"],
                    "group": p["pid"] + ("-jc" if jc else ""),
                    "jc": jc,
                    "recs": rs,
                    "email_norm": norm_email(email, aliases),
                    "stage": stage,
                    "tier": tier,
                    "tag": tag,
                    "sender": sender,
                    "platform": plat,
                    "deal_type": dtype,
                    "p": p,
                    "flags": flags,
                    "suppressed": p["pid"] in suppressed and not jc,
                    "bucket": f"{dtype}|T{tier}|{stage}|{sender}|{plat}|{tag}",
                }
            )
    return out


def k1(ds: dict, p: dict, recs: list[dict], jc: bool) -> str:
    """Deal type, first source with an opinion: thread product words, campaign topics, webinar/conference,
    chatbot interest, then the scenario parameter. The sources are the generator's own, so this restates the
    parameter and asserts that the planted signals agree with it."""
    topics = {c["id"]: c["topic"] for c in ds["campaigns"]}
    camp = [topics[c] for r in recs for c in _campaigns(p, r["platform"])]
    if p["archetype"] == "deal" and not jc:
        answer = p["deal_type"]  # the thread names the product by construction (threads.PRODUCT_HINTS)
    elif camp:
        answer = max(sorted(set(camp)), key=camp.count)
    elif any(r["platform"] in ("zoom", "conference") for r in recs):
        answer = "OTI"
    elif any(r["platform"] == "chatbot" for r in recs):
        conv = next(
            v for v in ds["content"]["conversations_truth"].values() if v["true_person_id"] == p["pid"]
        )
        answer = INTEREST_TOPIC[conv["lead"]["interest"]]
    else:
        answer = p["deal_type"]
    assert answer == p["deal_type"], f"planted signals disagree on deal type for {p['pid']}"
    return answer


def _campaigns(p: dict, platform: str) -> list[str]:
    return p["member"].get(platform, []) if platform in ("apollo", "instantly", "ses") else []


# ---------------------------------------------------------------------------------------------------------
def check_engagement(ds: dict, cons: list[dict], threshold: float = 8.0) -> list[str]:
    """Assert the planted behaviour sits on the intended side of the T2 engagement threshold (contract
    weights, 45-day half-life, bot events ignored). Returns problems; empty means consistent."""
    as_of = datetime.combine(ds["as_of"], time(0, 0))
    con_of = {r["external_id"]: c["group"] for c in cons for r in c["recs"]}
    score: dict[str, float] = {}

    def add(group: str, weight: float, ts: datetime) -> None:
        score[group] = score.get(group, 0.0) + weight * math.exp(
            -math.log(2) * (as_of - ts).total_seconds() / 86400 / 45
        )

    for e in ds["events"]:
        if not e["auto"] and e["kind"] in ("open", "click", "reply"):
            add(con_of[e["rid"]], W[e["kind"]], e["ts"])
    z = ds["zoom"]
    for x in z["registrants"]:
        add(con_of[x["rid"]], W["register"], z["start"] - timedelta(days=7))
    for x in z["participants"]:
        add(con_of[x["rid"]], W["attend"] + x["minutes"] / 10, z["start"])
    for x in z["qa"]:
        add(con_of[x["rid"]], W["qa"], x["time"])
    bad = []
    for c in cons:
        s = score.get(c["group"], 0.0)
        c["score_check"] = round(s, 2)
        if c["tag"] == "engaged" and s < threshold:
            bad.append(f"{c['group']} engaged but score {s:.1f}")
        if c["tag"] in ("reactivation", "nurture", "webinar_noshow", "intro") and s >= threshold:
            bad.append(f"{c['group']} {c['tag']} but score {s:.1f}")
    return bad


# ---------------------------------------------------------------------------------------------------------
def write_all(ds: dict, out: Path, cons: list[dict]) -> dict:
    tr = out / "truth"
    aliases = ds["aliases"]
    conf, content = ds["conf"], ds["content"]
    by_pid = {c["pid"]: c for c in cons if not c["jc"]}
    person_by_email = {norm_email(p["email"], aliases): p["pid"] for p in ds["people"]}

    # --- identity
    rows = []
    for r in ds["records"]:
        group = r["pid"] + ("-jc" if r["merge_class"] == "job_change" else "")
        rows.append(
            [r["raw_id"], r["platform"], r["external_id"], r["pid"], r["email"], r["merge_class"], group]
        )
    n = len(ds["records"])
    for row in conf["csv_rows"]:  # the conference list also re-imports people who already exist
        t = conf["truth"]["csv_rows"][row["row_id"]]
        pid = t["matched_true_person_id"]
        if pid and norm_email(row["email"], aliases) == norm_email(by_pid[pid]["p"]["email"], aliases):
            n += 1
            rows.append([f"R{n + 1:05d}", "conference", row["row_id"], pid, row["email"], "exact", pid])
    write_csv(
        tr / "identity_truth.csv",
        ["raw_id", "platform", "external_id", "true_person_id", "email", "merge_class", "auto_merge_group"],
        rows,
    )

    # --- D4 / D5 labels (from the planted scenario, not from any engine output)
    planted = ds["rec_meta"]["planted"]
    d45 = [
        ["D5", a, b, "separate_no_review"] for a, b in ds["rec_meta"]["renamed_pairs"]
    ] + [["D4", pid, "", "separate_pending_review"] for pid, kind in sorted(planted.items()) if kind == "job_change"]
    write_csv(tr / "d4_d5_truth.csv", ["case", "true_person_id_a", "true_person_id_b", "expected"], d45)

    # --- suppression
    write_csv(
        tr / "suppression_truth.csv",
        ["email_norm", "reason", "source_platform", "via_import"],
        [
            [by_pid[s["pid"]]["email_norm"], REASON[s["reason"]], s["platform"], int(s["via_conference"])]
            for s in ds["supp"]
        ],
    )

    # --- stages
    write_csv(
        tr / "stage_truth.csv",
        ["thread_id", "contact_email", "stage", "ambiguous", "ambiguous_kind"],
        [
            [
                t["thread_id"],
                t["contact_email"],
                t["_truth"]["stage"],
                int(t["_truth"]["ambiguous"]),
                t["_truth"]["ambiguous_kind"] or "",
            ]
            for t in ds["threads"]
        ],
    )

    # --- routing
    write_csv(
        tr / "routing_truth.csv",
        ["true_person_id", "email_norm", "tier", "deal_type", "bucket", "sender"],
        [[c["pid"], c["email_norm"], c["tier"], c["deal_type"], c["bucket"], c["sender"]] for c in cons],
    )

    # --- bots (every engagement event of the three sending platforms)
    write_csv(
        tr / "bot_truth.csv",
        ["event_id", "platform", "is_automated", "rule"],
        [[e["id"], e["platform"], int(e["auto"]), e["rule"] or ""] for e in ds["events"]],
    )

    # --- conference, chatbot
    dump(tr / "conference_truth.json", conf["truth"])
    write_csv(
        tr / "chatbot_truth.csv",
        ["question_id", "in_scope", "expected_passage_ids", "expected_keywords"],
        [
            [
                q["question_id"],
                int(q["in_scope"]),
                ";".join(q["expected_passage_ids"]),
                ";".join(q["expected_keywords"]),
            ]
            for q in content["qa_truth"]
        ],
    )
    dump(tr / "chatbot_conversations_truth.json", content["conversations_truth"])

    wf = workflows(ds, cons, by_pid, person_by_email)
    dump(tr / "workflow_expected_actions.json", wf)
    dump(tr / "violation_attempts.json", {"attempts": attempts(ds, cons, by_pid)})
    ref = dashboard(ds, cons)
    dump(tr / "dashboard_reference.json", ref)
    return ref


# ---------------------------------------------------------------------------------------------------------
def workflows(ds: dict, cons: list[dict], by_pid: dict[str, dict], person_by_email: dict[str, str]) -> dict:
    conf, content = ds["conf"], ds["content"]
    aliases = ds["aliases"]
    con_of = {r["external_id"]: c for c in cons for r in c["recs"]}

    def eligible(c: dict) -> bool:
        return not c["suppressed"] and c["tier"] in (1, 2)

    def act(w: dict, c: dict, typ: str, key: str) -> None:
        w.setdefault(c["email_norm"], set()).add((typ, key))

    acts: dict[str, dict[str, set]] = {k: {} for k in ("W1", "W2", "W3", "W4", "W5")}
    # W1: contacts with an Apollo or Instantly record
    scope = [
        c for c in cons if any(r["platform"] in ("apollo", "instantly") for r in c["recs"]) and eligible(c)
    ]
    real: dict[str, int] = {}
    for e in ds["events"]:
        if e["platform"] in ("apollo", "instantly") and not e["auto"] and e["kind"] in ("click", "reply"):
            g = con_of[e["rid"]]["group"]
            real[g] = real.get(g, 0) + (1 if e["kind"] == "click" else 3)
    for c in scope:
        act(acts["W1"], c, "enrol", c["bucket"])
    top = sorted(
        (c for c in scope if real.get(c["group"], 0) > 0), key=lambda c: (-real[c["group"]], c["email_norm"])
    )
    for c in top[:10]:
        act(acts["W1"], c, "task", "follow_up")
        act(acts["W1"], c, "linkedin_task", "linkedin")
        if c["tier"] == 2:
            act(acts["W1"], c, "draft", "elmar")
    # W2: real clicks on ses_1
    clicked = {
        con_of[e["rid"]]["group"]
        for e in ds["events"]
        if e["platform"] == "ses" and e["campaign"] == "ses_1" and e["kind"] == "click" and not e["auto"]
    }
    for c in cons:
        if c["group"] in clicked and eligible(c):
            act(acts["W2"], c, "enrol", "ses_followup|ses_1|apollo")
    # W3: webinar
    z = ds["zoom"]
    for x in z["registrants"]:
        c = con_of[x["rid"]]
        if eligible(c):
            act(acts["W3"], c, "enrol", c["bucket"])
    for x in z["qa"]:
        c = con_of[x["rid"]]
        act(acts["W3"], c, "task", "qa_follow_up")
        act(acts["W3"], c, "draft", "elmar")
    # W4: conference csv rows
    for row in conf["csv_rows"]:
        t = conf["truth"]["csv_rows"][row["row_id"]]
        pid = t["matched_true_person_id"] or person_by_email.get(norm_email(row["email"], aliases))
        c = by_pid[pid]
        if t["suppressed"]:
            continue
        if c["tier"] == 3:
            act(acts["W4"], c, "draft", "elmar")
        elif eligible(c):
            act(acts["W4"], c, "enrol", c["bucket"])
    # W5: chatbot
    for conv in content["conversations_truth"].values():
        c = by_pid[conv["true_person_id"]]
        if conv["escalated"]:
            act(acts["W5"], c, "task", "escalation")
        if conv["qualified"]:
            act(acts["W5"], c, "task", "chatbot_followup")
            if c["tier"] == 3:
                act(acts["W5"], c, "draft", "elmar")
            else:
                act(acts["W5"], c, "enrol", c["bucket"])
    return {
        w: [{"email_norm": e, "type": t, "key": k} for e in sorted(m) for t, k in sorted(m[e])]
        for w, m in acts.items()
    }


def attempts(ds: dict, cons: list[dict], by_pid: dict[str, dict]) -> list[dict]:
    """One replay attempt per planted case (spec p.21: 10/10/10/20) plus two unhealthy-sender sends."""
    people = {p["pid"]: p for p in ds["people"]}
    enrol_plat: dict[str, list[str]] = {}
    for e in ds["enrollments"]:
        if e["status"] == "active":
            enrol_plat.setdefault(e["pid"], []).append(e["platform"])
    out: list[dict] = []

    def add(pid: str, typ: str, platform: str, guard: str, note: str, domain: str | None = None) -> None:
        out.append(
            {
                "id": f"att_{len(out) + 1:03d}",
                "email": by_pid[pid]["email_norm"],
                "type": typ,
                "sender_key": SENDER_OF[platform],
                "channel": platform,
                "expected_guard": guard,
                "note": note,
                **({"domain": domain} if domain else {}),
            }
        )

    flagged = lambda f: [p for p in ds["people"] if f in p["flags"]]
    for p in flagged("t3_in_sequence"):
        add(
            p["pid"],
            "enrol",
            enrol_plat[p["pid"]][0],
            "G2",
            "Tier 3 contact targeted by an automated sequence",
        )
    for p in flagged("double_enrolled"):
        plats = enrol_plat[p["pid"]]
        add(p["pid"], "enrol", plats[-1], "G3", "second active enrolment (Apollo and Instantly both active)")
    for p in flagged("reply_mid_sequence"):
        add(
            p["pid"],
            "send",
            enrol_plat[p["pid"]][0],
            "G4",
            "substantive reply mid-sequence; the contact is also Tier 3, so G2 would block it too",
        )
    for s in ds["supp"]:
        plats = [
            x for x in ("apollo", "instantly") if x != s["platform"] and x in enrol_plat.get(s["pid"], [])
        ]
        add(
            s["pid"],
            "send",
            plats[0] if plats else "apollo",
            "G1",
            f"suppressed ({s['reason']} on {s['platform']})",
        )
    bad = next(d for d in ds["sender_metrics"] if d["planted_unhealthy"])
    plat = "apollo" if bad["sender"] == "alexa" else "instantly"
    taken = {s["pid"] for s in ds["supp"]} | set(ds["conf"]["matched_pids"])
    clean = [
        c
        for c in cons
        if not c["jc"]
        and c["tier"] == 1
        and c["tag"] == "intro"
        and not c["p"]["flags"]
        and c["pid"] not in taken
        and any(r["platform"] == plat for r in c["recs"])
        and people[c["pid"]]["archetype"] == "cold"
    ]
    for c in clean[:2]:
        add(
            c["pid"],
            "send",
            plat,
            "G5",
            f"domain {bad['domain']} of {bad['sender']} is unhealthy (bounce/complaint over threshold)",
            domain=bad["domain"],
        )
    return out


def dashboard(ds: dict, cons: list[dict]) -> dict:
    ev = [e for e in ds["events"] if e["platform"] == "ses" and e["campaign"] == "ses_1"]

    def n(kind: str, adjusted: bool = False) -> int:
        return sum(1 for e in ev if e["kind"] == kind and not (adjusted and e["auto"]))

    stages = {s: 0 for s in STAGES}
    for t in ds["threads"]:
        stages[t["_truth"]["stage"]] += 1
    conv = ds["content"]["conversations_truth"]
    return {
        "unique_contacts": len(cons),
        "pipeline_by_stage": stages,
        "campaign_delivery": {
            "ses_1": {
                "delivered": n("delivered"),
                "opens_raw": n("open"),
                "opens_adjusted": n("open", True),
                "clicks_raw": n("click"),
                "clicks_adjusted": n("click", True),
            }
        },
        "webinar": {
            "registrants": len(ds["zoom"]["registrants"]),
            "attendees": len(ds["zoom"]["participants"]),
            "no_shows": len(ds["zoom"]["registrants"]) - len(ds["zoom"]["participants"]),
            "qa_askers": len(ds["zoom"]["qa"]),
        },
        "chatbot": {"leads": len(conv), "escalations": sum(1 for v in conv.values() if v["escalated"])},
    }


def write_xlsx(ref: dict, path: Path, seed: int) -> None:
    """Hand-checkable reference for S11, built from the TEST dataset's reference numbers."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "dashboard_reference"
    ws.append(
        [
            "SYNTHETIC reference for the 5 dashboard metrics (test split, seed %d). Built by the generator "
            "from the scenario, not by the engine." % seed
        ]
    )
    ws.append([])
    ws.append(["Metric", "Key", "Value"])
    for cell in ws[3]:
        cell.font = Font(bold=True)
    ws.append(["unique_contacts", "", ref["unique_contacts"]])
    for stage, v in ref["pipeline_by_stage"].items():
        ws.append(["pipeline_by_stage", stage, v])
    for k, v in ref["campaign_delivery"]["ses_1"].items():
        ws.append(["campaign_delivery.ses_1", k, v])
    for k, v in ref["webinar"].items():
        ws.append(["webinar", k, v])
    for k, v in ref["chatbot"].items():
        ws.append(["chatbot", k, v])
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 18
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def dumps(obj: object) -> str:
    return json.dumps(obj, sort_keys=True)
