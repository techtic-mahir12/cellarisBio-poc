"""Write the API-shaped platform fixtures, threads, kb/voice files and meta.json for one dataset.

The internal event/enrolment lists (events.py) are converted here; truth never reads these files."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .records import PLATFORMS  # noqa: F401  (documents the platform names used below)

LINK_BASE = "https://links.cellarisbio.example/"


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def dump(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def assign_event_ids(ds: dict) -> None:
    """Ids are sequential in time order per platform; the prefix is the platform, nothing else."""
    prefix = {"apollo": "act", "instantly": "iev", "ses": "sev"}
    n: dict[str, int] = {}
    for e in ds["events"]:
        n[e["platform"]] = n.get(e["platform"], 0) + 1
        e["id"] = f"{prefix[e['platform']]}_{n[e['platform']]:06d}"


def finalize_external_ids(ds: dict) -> None:
    """Outlook, conference and chatbot source records take the id their adapter will see."""
    conf, content, orgs = ds["conf"], ds["content"], ds["orgs"]
    aliases = {o["alias_domain"]: o["domain"] for o in orgs if o["alias_domain"]}
    thread_of = ds["thread_of"]
    row_by_email = {norm_email(r["email"], aliases): r["row_id"] for r in conf["csv_rows"]}
    conv_by_pid = {v["true_person_id"]: k for k, v in content["conversations_truth"].items()}
    for r in ds["records"]:
        if r["platform"] == "outlook":
            r["external_id"] = thread_of[r["pid"]]["thread_id"]
        elif r["platform"] == "conference":
            r["external_id"] = row_by_email[norm_email(r["email"], aliases)]
        elif r["platform"] == "chatbot":
            r["external_id"] = conv_by_pid[r["pid"]]


def norm_email(email: str, aliases: dict[str, str]) -> str:
    local, _, dom = email.strip().lower().partition("@")
    return f"{local.split('+')[0]}@{aliases.get(dom, dom)}"


def _recs(ds: dict, platform: str) -> list[dict]:
    return [r for r in ds["records"] if r["platform"] == platform]


def _enrol_ids(ds: dict, platform: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for e in ds["enrollments"]:
        if e["platform"] == platform:
            out.setdefault(e["rid"], []).append(e["campaign"])
    return out


def build_apollo(ds: dict) -> dict:
    optout = {s["rid"] for s in ds["supp"] if s["reason"] == "optout" and s["platform"] == "apollo"}
    seqs = _enrol_ids(ds, "apollo")
    camps = [c for c in ds["campaigns"] if c["platform"] == "apollo"]
    return {
        "sequences": [
            {"id": c["id"], "name": c["name"], "owner": c["owner"], "topic": c["topic"]} for c in camps
        ],
        "contacts": [
            {
                "id": r["external_id"],
                "first_name": r["first"],
                "last_name": r["last"],
                "email": r["email"],
                "title": r["title"],
                "organization_name": r["org"],
                "organization_domain": r["org_domain"],
                "unsubscribed": r["external_id"] in optout,
                "sequence_ids": seqs.get(r["external_id"], []),
            }
            for r in _recs(ds, "apollo")
        ],
        "activities": [
            {
                "id": e["id"],
                "contact_id": e["rid"],
                "sequence_id": e["campaign"],
                "message_id": e["msg"],
                "type": e["kind"],
                "ts": iso(e["ts"]),
                "delivered_ts": iso(e["dts"]),
                "user_agent": e["ua"],
                "ip": e["ip"],
                "link_id": e["link"],
            }
            for e in ds["events"]
            if e["platform"] == "apollo"
        ],
        "enrollments": [
            {
                "contact_id": e["rid"],
                "sequence_id": e["campaign"],
                "status": e["status"],
                "next_step_at": e["next_step_at"],
            }
            for e in ds["enrollments"]
            if e["platform"] == "apollo"
        ],
    }


def build_instantly(ds: dict) -> dict:
    optout = {s["rid"] for s in ds["supp"] if s["reason"] == "optout" and s["platform"] == "instantly"}
    camps = [c for c in ds["campaigns"] if c["platform"] == "instantly"]
    kind = {
        "delivered": "email_sent",
        "open": "email_opened",
        "click": "link_clicked",
        "reply": "reply_received",
    }
    return {
        "campaigns": [
            {"id": c["id"], "name": c["name"], "owner": c["owner"], "topic": c["topic"]} for c in camps
        ],
        "leads": [
            {
                "id": r["external_id"],
                "email": r["email"],
                "first_name": r["first"],
                "last_name": r["last"],
                "title": r["title"],
                "company_name": r["org"],
                "company_domain": r["org_domain"],
                "status": "unsubscribed" if r["external_id"] in optout else "active",
            }
            for r in _recs(ds, "instantly")
        ],
        "events": [
            {
                "id": e["id"],
                "lead_id": e["rid"],
                "campaign_id": e["campaign"],
                "message_id": e["msg"],
                "event_type": kind[e["kind"]],
                "timestamp": iso(e["ts"]),
                "delivered_at": iso(e["dts"]),
                "user_agent": e["ua"],
                "ip_address": e["ip"],
                "link_id": e["link"],
            }
            for e in ds["events"]
            if e["platform"] == "instantly"
        ],
        "enrollments": [
            {
                "lead_id": e["rid"],
                "campaign_id": e["campaign"],
                "status": e["status"],
                "next_step_at": e["next_step_at"],
            }
            for e in ds["enrollments"]
            if e["platform"] == "instantly"
        ],
    }


def build_ses(ds: dict) -> dict:
    optout = {s["rid"] for s in ds["supp"] if s["reason"] == "optout" and s["platform"] == "ses"}
    person = {p["pid"]: p for p in ds["people"]}
    email_of = {r["external_id"]: r["email"] for r in ds["records"] if r["platform"] == "ses"}
    typ = {
        "delivered": "Delivery",
        "open": "Open",
        "click": "Click",
        "bounce": "Bounce",
        "complaint": "Complaint",
    }
    events = []
    for e in (x for x in ds["events"] if x["platform"] == "ses"):
        ev = {
            "id": e["id"],
            "eventType": typ[e["kind"]],
            "subscriber_id": e["rid"],
            "mail": {
                "messageId": e["msg"],
                "destination": [email_of[e["rid"]]],
                "timestamp": iso(e["ts"]),
                "campaign_id": e["campaign"],
                "delivered_ts": iso(e["dts"]),
            },
        }
        if e["kind"] == "open":
            ev["open"] = {"timestamp": iso(e["ts"]), "userAgent": e["ua"], "ipAddress": e["ip"]}
        elif e["kind"] == "click":
            ev["click"] = {
                "timestamp": iso(e["ts"]),
                "userAgent": e["ua"],
                "ipAddress": e["ip"],
                "link": LINK_BASE + e["link"],
                "linkId": e["link"],
            }
        elif e["kind"] == "bounce":
            ev["bounce"] = {"bounceType": "Permanent", "timestamp": iso(e["ts"])}
        elif e["kind"] == "complaint":
            ev["complaint"] = {"timestamp": iso(e["ts"])}
        events.append(ev)
    camps = [c for c in ds["campaigns"] if c["platform"] == "ses"]
    return {
        "lists": [{"id": c["id"], "name": c["name"], "topic": c["topic"]} for c in camps],
        "subscribers": [
            {
                "id": r["external_id"],
                "email": r["email"],
                "first_name": r["first"],
                "last_name": r["last"],
                "title": r["title"],
                "org_name": r["org"],
                "org_domain": r["org_domain"],
                "list_id": person[r["pid"]]["member"]["ses"][0],
                "status": "UNSUBSCRIBED" if r["external_id"] in optout else "SUBSCRIBED",
            }
            for r in _recs(ds, "ses")
        ],
        "events": events,
    }


def build_zoom_json(ds: dict) -> dict:
    z = ds["zoom"]
    web = next(c for c in ds["campaigns"] if c["platform"] == "zoom")
    return {
        "webinar": {
            "id": "wbn_1",
            "topic": web["name"],
            "start_time": iso(z["start"]),
            "duration_min": 60,
            "campaign_id": web["id"],
        },
        "registrants": [
            {
                "id": x["rid"],
                "email": x["rec"]["email"],
                "first_name": x["rec"]["first"],
                "last_name": x["rec"]["last"],
                "job_title": x["rec"]["title"],
                "org": x["rec"]["org"],
                "org_domain": x["rec"]["org_domain"],
                "status": "approved",
            }
            for x in z["registrants"]
        ],
        "participants": [
            {
                "registrant_id": x["rid"],
                "email": x["email"],
                "join_time": iso(x["join"]),
                "leave_time": iso(x["leave"]),
                "duration_min": x["minutes"],
            }
            for x in z["participants"]
        ],
        "qa": [
            {
                "registrant_id": x["rid"],
                "email": x["email"],
                "question": x["question"],
                "time": iso(x["time"]),
            }
            for x in z["qa"]
        ],
    }


def public_thread(t: dict) -> dict:
    """Only the contract keys: no stage, deal type or truth."""
    return {
        "thread_id": t["thread_id"],
        "contact_email": t["contact_email"],
        "subject": t["subject"],
        "messages": t["messages"],
    }


ENRICHMENT_NOTE = (
    "STAND-IN for an enrichment provider (Apollo/Clearbit-style lookup). Fixed table, SYNTHETIC, "
    "covers about 85% of raw emails on purpose; the engine only fills fields that are empty."
)


def build_enrichment(ds: dict) -> dict:
    """Fixed lookup keyed by raw email: title, research focus, target class, org domain.

    Own sub-seed, so adding this file does not change any other generated file. Read by the engine only
    through the enrichment step; never used as truth."""
    import random

    rng = random.Random(f"{ds['seed']}:enrichment")
    target = {p["pid"]: p["target_class"] for p in ds["people"]}
    by_email: dict[str, dict] = {}
    for r in sorted(ds["records"], key=lambda x: x["raw_id"]):
        key = r["email"].lower()
        if key in by_email or rng.random() > 0.85:
            continue
        by_email[key] = {
            "title": r["title"],
            "research_focus": r["focus"],
            "target_class": target[r["pid"]],
            "org_domain": r["org_domain"],
        }
    return {"_note": ENRICHMENT_NOTE, "by_email": dict(sorted(by_email.items()))}


def write_all(ds: dict, out: Path) -> None:
    fx = out / "fixtures"
    aliases = {o["alias_domain"]: o["domain"] for o in ds["orgs"] if o["alias_domain"]}
    dump(fx / "reference.json", {"domain_aliases": aliases})
    dump(fx / "enrichment.json", build_enrichment(ds))
    dump(fx / "apollo.json", build_apollo(ds))
    dump(fx / "instantly.json", build_instantly(ds))
    dump(fx / "ses.json", build_ses(ds))
    dump(fx / "zoom.json", build_zoom_json(ds))
    conf = ds["conf"]
    dump(
        fx / "conference.json",
        {"event": conf["event"], "csv_rows": conf["csv_rows"], "images": conf["images"]},
    )
    dump(fx / "chatbot.json", {"conversations": ds["content"]["conversations"]})
    dump(
        fx / "sender_metrics.json",
        {
            "note": "SYNTHETIC mock 30-day sending metrics per domain",
            "domains": [
                {k: v for k, v in d.items() if k != "planted_unhealthy"} for d in ds["sender_metrics"]
            ],
        },
    )
    for t in ds["threads"]:
        dump(out / "threads" / f"{t['thread_id']}.json", public_thread(t))
    c = ds["content"]
    dump(out / "kb" / "knowledge.json", {"passages": c["passages"]})
    dump(out / "kb" / "questions.json", {"questions": c["questions"]})
    dump(out / "voice" / "elmar_samples.json", {"samples": c["voice_elmar"]})
    dump(out / "voice" / "corporate_samples.json", {"samples": c["voice_corporate"]})
    dump(out / "meta.json", {"seed": ds["seed"], "split": ds["split"], "as_of": ds["as_of"].isoformat()})
