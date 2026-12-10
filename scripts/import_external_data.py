"""Convert an externally supplied synthetic dataset (API-shaped fixtures) into the app's dataset format.

    python scripts/import_external_data.py --src <source data dir> --out data/ext

`--src` holds `dev/` and `test/` (or is itself one split dir: it has `fixtures/`). Each split is written to
`<out>/<split>/` in the layout the adapters read (fixtures/, threads/, images/, kb/, voice/, meta.json).

Idempotent and deterministic: the split output folder is rebuilt from scratch, files are sorted and JSON is
written with a fixed layout. The source `truth/` folder is copied verbatim to `<split>/truth_external/`
(never `truth/`) and is not read or interpreted. `id_map.json` maps new ids back to source ids.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path

OWN_EMAIL = "elmar@cellarisbio.example"
AUTO_SUBJECT = re.compile(r"^\s*(automatic reply|auto[- ]?reply|out of office|undeliverable)", re.I)
AUTO_BODY = re.compile(r"(out of the office|automatic reply|auto-?generated|automated response)", re.I)


# ---- helpers ------------------------------------------------------------------------------------------
def rj(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def wj(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def ts(value) -> str | None:
    """Source timestamp (ISO, maybe `Z`) -> naive UTC ISO string the adapter's parse_ts accepts."""
    if not value:
        return None
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
    return dt.isoformat(timespec="seconds")


def topic_of(name: str) -> str:
    n = name.lower()
    if "services" in n:
        return "MT_SERVICES"
    if "reagent" in n:
        return "MT_REAGENTS"
    return "OTI"


def owner_of(email: str | None) -> str | None:
    return email.split("@")[0].lower() if email else None


def link_id(url: str | None) -> str | None:
    return url.rstrip("/").rsplit("/", 1)[-1] if url else None


def domain_of(email: str) -> str:
    return email.strip().rsplit("@", 1)[-1].lower() if "@" in email else ""


class Clock:
    """Tracks the latest event/message timestamp -> meta.as_of."""

    def __init__(self) -> None:
        self.latest = ""

    def see(self, value: str | None) -> None:
        if value and value > self.latest:
            self.latest = value


# ---- platforms ----------------------------------------------------------------------------------------
def conv_apollo(src: dict, clock: Clock) -> dict:
    seqs = [
        {
            "id": c["id"],
            "name": c.get("name", ""),
            "owner": owner_of(c.get("user_email")),
            "topic": topic_of(c.get("name", "")),
            "active": c.get("active"),
            "num_steps": c.get("num_steps"),
        }
        for c in src.get("emailer_campaigns", [])
    ]
    msgs = {m["id"]: m for m in src.get("emailer_messages", [])}
    unsub = {a["contact_id"] for a in src.get("activities", []) if a["type"] == "unsubscribe"}
    contacts, enrollments = [], []
    for c in src.get("contacts", []):
        org = c.get("organization") or {}
        statuses = c.get("contact_campaign_statuses", [])
        contacts.append(
            {
                "id": c["id"],
                "first_name": c.get("first_name", ""),
                "last_name": c.get("last_name", ""),
                "email": c.get("email", ""),
                "title": c.get("title"),
                "organization_name": c.get("organization_name") or org.get("name"),
                "organization_domain": org.get("primary_domain"),
                "unsubscribed": c["id"] in unsub or c.get("email_status") == "unsubscribed",
                "sequence_ids": [s["emailer_campaign_id"] for s in statuses],
            }
        )
        for s in statuses:
            st = {"finished": "completed"}.get(s.get("status"), s.get("status"))
            enrollments.append(
                {
                    "contact_id": c["id"],
                    "sequence_id": s["emailer_campaign_id"],
                    "status": st if st in ("active", "paused", "completed") else "paused",
                    "next_step_at": ts(s.get("next_step_scheduled_at")),
                }
            )
    acts = []
    for m in src.get("emailer_messages", []):
        t = ts(m.get("completed_at"))
        clock.see(t)
        acts.append(
            {
                "id": m["id"],
                "contact_id": m["contact_id"],
                "sequence_id": m["emailer_campaign_id"],
                "message_id": m["id"],
                "type": "delivered",
                "ts": t,
                "delivered_ts": t,
                "user_agent": None,
                "ip": None,
                "link_id": None,
                "step": m.get("emailer_step_position"),
            }
        )
    for a in src.get("activities", []):
        m = msgs.get(a.get("emailer_message_id"), {})
        t = ts(a["occurred_at"])
        clock.see(t)
        row = {
            "id": a["id"],
            "contact_id": a["contact_id"],
            "sequence_id": a.get("emailer_campaign_id"),
            "message_id": a.get("emailer_message_id"),
            "type": a["type"],
            "ts": t,
            "delivered_ts": ts(m.get("completed_at")),
            "user_agent": a.get("user_agent"),
            "ip": a.get("ip_address"),
            "link_id": link_id(a.get("url")),
        }
        if a.get("body"):
            row["body"] = a["body"]
        acts.append(row)
    acts.sort(key=lambda r: (r["ts"] or "", r["id"]))
    return {"sequences": seqs, "contacts": contacts, "activities": acts, "enrollments": enrollments}


def conv_instantly(src: dict, clock: Clock) -> dict:
    camps = []
    steps: dict[str, list[int]] = {}
    for c in src.get("campaigns", []):
        seq = (c.get("sequences") or [{}])[0].get("steps", [])
        steps[c["id"]] = [int(s.get("delay_days", 0)) for s in seq]
        camps.append(
            {
                "id": c["id"],
                "name": c.get("name", ""),
                "owner": owner_of((c.get("email_list") or [None])[0]),
                "topic": topic_of(c.get("name", "")),
                "status": c.get("status"),
            }
        )
    events = src.get("events", [])
    gone = {  # lead emails that unsubscribed or hard-bounced, per campaign
        (e["lead_email"].lower(), e["campaign_id"])
        for e in events
        if e["event_type"] == "lead_unsubscribed" or (e["event_type"] == "email_bounced")
    }
    leads, by_pair, by_email = [], {}, {}
    for ld in src.get("leads", []):
        status = ld.get("status")
        if status in ("bounced", "unsubscribed") or (ld["email"].lower(), ld.get("campaign")) in gone:
            status = "unsubscribed"  # the adapter only reads opt-out; bounces are kept as suppression
        leads.append(
            {
                "id": ld["id"],
                "email": ld["email"],
                "first_name": ld.get("first_name", ""),
                "last_name": ld.get("last_name", ""),
                "title": (ld.get("payload") or {}).get("title"),
                "company_name": ld.get("company_name"),
                "company_domain": ld.get("company_domain"),
                "status": status,
                "campaign_id": ld.get("campaign"),
                "source_status": ld.get("status"),
            }
        )
        by_pair[(ld["email"].lower(), ld.get("campaign"))] = ld["id"]
        by_email.setdefault(ld["email"].lower(), ld["id"])

    def lead_for(email: str, camp: str) -> str:
        lid = by_pair.get((email.lower(), camp)) or by_email.get(email.lower())
        if lid is None:  # an event for an unknown lead: keep the person
            lid = f"ins_x_{len(by_email) + 1:05d}"
            leads.append(
                {"id": lid, "email": email, "first_name": "", "last_name": "", "status": "active",
                 "campaign_id": camp}
            )
            by_email[email.lower()] = lid
            by_pair[(email.lower(), camp)] = lid
        return lid

    sent_at: dict[tuple, str] = {}
    last_sent: dict[tuple, tuple[str, int]] = {}
    for e in sorted(events, key=lambda x: (x["timestamp"], x["id"])):
        if e["event_type"] == "email_sent":
            lid = lead_for(e["lead_email"], e["campaign_id"])
            sent_at.setdefault((lid, e["campaign_id"], e["step"]), ts(e["timestamp"]))
            last_sent[(lid, e["campaign_id"])] = (ts(e["timestamp"]), e["step"])
    out = []
    for e in events:
        lid = lead_for(e["lead_email"], e["campaign_id"])
        t = ts(e["timestamp"])
        clock.see(t)
        row = {
            "id": e["id"],
            "lead_id": lid,
            "campaign_id": e["campaign_id"],
            "message_id": f"{e['campaign_id']}:{lid}:{e.get('step')}",
            "event_type": e["event_type"],
            "timestamp": t,
            "delivered_at": sent_at.get((lid, e["campaign_id"], e.get("step"))),
            "user_agent": e.get("user_agent"),
            "ip_address": e.get("ip"),
            "link_id": link_id(e.get("link")),
            "step": e.get("step"),
        }
        for k in ("reply_text", "bounce_type", "link"):
            if e.get(k):
                row[k] = e[k]
        out.append(row)
    out.sort(key=lambda r: (r["timestamp"], r["id"]))
    enrollments = []
    for ld in src.get("leads", []):
        st = ld.get("status")
        if st == "not_contacted":
            continue
        status = st if st in ("active", "completed") else "paused"
        nxt = None
        ls = last_sent.get((ld["id"], ld.get("campaign")))
        sched = steps.get(ld.get("campaign"), [])
        if status == "active" and ls and ls[1] < len(sched):
            nxt = (datetime.fromisoformat(ls[0]) + timedelta(days=sched[ls[1]])).isoformat(timespec="seconds")
        enrollments.append(
            {"lead_id": ld["id"], "campaign_id": ld.get("campaign"), "status": status, "next_step_at": nxt}
        )
    return {"campaigns": camps, "leads": leads, "events": out, "enrollments": enrollments}


def conv_ses(src: dict, clock: Clock, idmap: dict) -> dict:
    camps = sorted(src.get("campaigns", []), key=lambda c: (c.get("sent_at", ""), c["id"]))
    cmap = {c["id"]: f"ses_{i}" for i, c in enumerate(camps, 1)}
    idmap["ses_campaigns"] = {v: k for k, v in cmap.items()}
    lists = [
        {"id": cmap[c["id"]], "name": c.get("name", ""), "topic": c.get("topic_deal_type"),
         "sent_at": ts(c.get("sent_at"))}
        for c in camps
    ]
    subs, seen = [], set()
    for cl in src.get("contact_lists", []):
        for c in cl.get("Contacts", []):
            email = c["EmailAddress"]
            if email in seen:
                continue
            seen.add(email)
            attrs = json.loads(c.get("AttributesData") or "{}")
            prefs = c.get("TopicPreferences", [])
            out_ = c.get("UnsubscribeAll") or any(p.get("SubscriptionStatus") == "OPT_OUT" for p in prefs)
            subs.append(
                {
                    "id": email,
                    "email": email,
                    "first_name": attrs.get("first_name", ""),
                    "last_name": attrs.get("last_name", ""),
                    "title": attrs.get("title"),
                    "org_name": attrs.get("organization"),
                    "org_domain": domain_of(email),
                    "list_id": cl["ContactListName"],
                    "status": "UNSUBSCRIBED" if out_ else "SUBSCRIBED",
                }
            )
    events = src.get("events", [])
    deliv: dict[str, str] = {}
    for e in events:
        if e["eventType"] == "Delivery":
            deliv[e["mail"]["messageId"]] = ts((e.get("delivery") or {}).get("timestamp") or e["mail"]["timestamp"])
    out = []
    for e in events:
        mail = e["mail"]
        dest = mail["destination"][0]
        if dest not in seen:
            seen.add(dest)
            subs.append({"id": dest, "email": dest, "first_name": "", "last_name": "", "org_domain": domain_of(dest),
                         "status": "SUBSCRIBED"})
        camp = (mail.get("tags", {}).get("campaign") or [None])[0]
        row = {
            "id": e["eventId"],
            "eventType": e["eventType"],
            "subscriber_id": dest,
            "mail": {
                "messageId": mail["messageId"],
                "source": mail.get("source"),
                "destination": mail["destination"],
                "timestamp": ts(mail["timestamp"]),
                "campaign_id": cmap.get(camp, camp),
                "delivered_ts": deliv.get(mail["messageId"]),
            },
        }
        latest = row["mail"]["timestamp"]
        for key in ("delivery", "open", "click", "bounce", "complaint", "subscription"):
            blk = e.get(key)
            if blk is None:
                continue
            blk = dict(blk)
            if blk.get("timestamp"):
                blk["timestamp"] = ts(blk["timestamp"])
                latest = max(latest, blk["timestamp"])
            if key == "click":
                blk["linkId"] = link_id(blk.get("link"))
            row[key] = blk
        clock.see(latest)
        out.append(row)
    out.sort(key=lambda r: (r["mail"]["timestamp"], r["id"]))
    return {"lists": lists, "subscribers": subs, "events": out}


def conv_zoom(src: dict, clock: Clock) -> dict:
    w = src.get("webinar") or {}
    start = ts(w.get("start_time"))
    webinar = {
        "id": str(w.get("id", "wbn_1")),
        "topic": w.get("topic", ""),
        "start_time": start,
        "duration_min": w.get("duration"),
        "campaign_id": "web_1",
        "topic_deal_type": w.get("topic_deal_type"),
    }
    regs, by_email = [], {}

    def reg_for(email: str, name: str = "") -> str:
        rid = by_email.get(email.lower())
        if rid is None:
            first, _, last = name.strip().partition(" ")
            rid = f"zoo_x_{len(by_email) + 1:05d}"
            regs.append({"id": rid, "email": email, "first_name": first, "last_name": last, "job_title": None,
                         "org": None, "org_domain": domain_of(email), "registered_at": None, "status": "walk_in"})
            by_email[email.lower()] = rid
        return rid

    for r in src.get("registrants", []):
        regs.append(
            {
                "id": r["id"], "email": r["email"], "first_name": r.get("first_name", ""),
                "last_name": r.get("last_name", ""), "job_title": r.get("job_title"), "org": r.get("org"),
                "org_domain": domain_of(r["email"]), "registered_at": ts(r.get("create_time")),
                "status": r.get("status"),
            }
        )
        by_email.setdefault(r["email"].lower(), r["id"])
        clock.see(ts(r.get("create_time")))
    people: dict[str, dict] = {}
    for p in sorted(src.get("participants", []), key=lambda x: (x["join_time"], x["id"])):
        email = p.get("user_email", "")
        cur = people.get(email.lower())
        if cur is None:
            people[email.lower()] = cur = {
                "registrant_id": reg_for(email, p.get("name", "")), "email": email, "name": p.get("name"),
                "join_time": ts(p["join_time"]), "leave_time": ts(p["leave_time"]), "seconds": 0, "sessions": 0,
            }
        cur["leave_time"] = max(cur["leave_time"], ts(p["leave_time"]))
        cur["seconds"] += int(p.get("duration", 0))
        cur["sessions"] += 1
        clock.see(ts(p["leave_time"]))
    parts = [
        {"registrant_id": c["registrant_id"], "email": c["email"], "name": c["name"], "join_time": c["join_time"],
         "leave_time": c["leave_time"], "duration_min": round(c["seconds"] / 60, 1), "sessions": c["sessions"]}
        for c in people.values()
    ]
    qa = []
    for q in sorted((src.get("qa") or {}).get("questions", []), key=lambda x: x["create_time"]):
        qa.append({"registrant_id": reg_for(q["email"], q.get("name", "")), "email": q["email"],
                   "question": q.get("question", ""), "time": ts(q["create_time"])})
        clock.see(ts(q["create_time"]))
    clock.see(start)
    return {"webinar": webinar, "registrants": regs, "participants": parts, "qa": qa}


def conv_conference(src: dict, clock: Clock) -> dict:
    ev = src.get("event") or {}
    event = {
        "id": "conf_1", "name": ev.get("name", ""), "date": ev.get("start"), "campaign_id": "conf_1",
        "city": ev.get("city"), "start": ev.get("start"), "end": ev.get("end"),
    }
    rows = [
        {
            "row_id": s["scan_id"], "name": s.get("full_name", ""), "email": s.get("email", ""),
            "affiliation": s.get("company"), "research_topic": s.get("notes") or None, "kind": "badge_scan",
            "title": s.get("job_title"), "scanned_at": ts(s.get("scanned_at")),
        }
        for s in src.get("badge_scans", [])
    ]
    clock.see(ev.get("start"))
    for r in rows:
        clock.see(r["scanned_at"])
    images = [{"file": f"images/{u}", "kind": None} for u in sorted(src.get("uploads", []))]
    return {"event": event, "csv_rows": rows, "images": images}


def conv_chatbot(src: dict, clock: Clock) -> dict:
    convs = []
    for s in src.get("sessions", []):
        turns = [{"role": "user", "text": t["text"], "t": ts(t.get("t"))} for t in s.get("visitor_turns", [])]
        for t in turns:
            clock.see(t["t"])
        convs.append({"id": s["session_id"], "started_at": ts(s.get("started_at")), "page_url": s.get("page_url"),
                      "turns": turns})
    return {"site": src.get("site"), "conversations": convs}


def conv_senders(src: dict) -> dict:
    dns = src.get("dns_fixture", {})
    senders = {s["domain"]: s for s in src.get("senders", [])}
    rows = []
    for m in src.get("metrics_30d", []):
        d, sent = m["domain"], max(int(m.get("sent", 0)), 1)
        s = senders.get(d, {})
        rec = dns.get(d, {})
        rows.append(
            {
                "domain": d,
                "sender": (s.get("name") or "").lower() or None,
                "email": s.get("email"),
                "channel": s.get("channel"),
                "daily_cap": s.get("daily_cap"),
                "sent_30d": m.get("sent", 0),
                "bounce_rate": round(m.get("bounces", 0) / sent, 4),
                "complaint_rate": round(m.get("complaints", 0) / sent, 4),
                "dns": {
                    "spf": (rec.get("TXT") or [None])[0],
                    "dkim": (rec.get("selector1._domainkey") or [None])[0],
                    "dmarc": (rec.get("_dmarc") or [None])[0],
                    "mx": rec.get("MX", []),
                },
            }
        )
    return {"note": "Mock 30-day sending metrics per domain (external dataset)", "domains": rows}


# ---- threads / kb / voice -----------------------------------------------------------------------------
def conv_threads(tdir: Path, own: str, clock: Clock, idmap: dict) -> dict[str, dict]:
    raw = [rj(p) for p in sorted(tdir.glob("*.json"))] if tdir.exists() else []
    raw = [t for t in raw if t.get("messages")]
    for t in raw:
        t["messages"].sort(key=lambda m: (m["sentDateTime"], m["id"]))
    raw.sort(key=lambda t: (t["messages"][0]["sentDateTime"], t["conversationId"]))
    out, own = {}, own.lower()
    idmap["threads"] = {}
    for i, t in enumerate(raw, 1):
        tid = f"th_{i:04d}"
        idmap["threads"][tid] = t["conversationId"]
        contact, msgs = "", []
        for j, m in enumerate(t["messages"], 1):
            frm = m["from"]["emailAddress"]["address"]
            to = (m.get("toRecipients") or [{"emailAddress": {"address": ""}}])[0]["emailAddress"]["address"]
            outbound = frm.lower() == own
            if not contact:
                contact = to if outbound else frm
            body = m.get("body", {}).get("content", "")
            auto = bool(AUTO_SUBJECT.search(m.get("subject", "")) or AUTO_BODY.search(body))
            sent = ts(m["sentDateTime"])
            clock.see(sent)
            msg = {
                "id": f"{tid}-m{j:02d}", "thread_id": tid, "from": frm, "to": to, "sent_at": sent,
                "direction": "outbound" if outbound else "inbound", "automated": auto,
                "subject": m.get("subject", ""), "body": body, "graph_id": m["id"],
            }
            if m.get("attachments"):
                msg["attachments"] = [a.get("name", a) if isinstance(a, dict) else a for a in m["attachments"]]
            msgs.append(msg)
        out[tid] = {"thread_id": tid, "contact_email": contact, "subject": t["messages"][0].get("subject", ""),
                    "messages": msgs}
    return out


def slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")


def conv_kb(kdir: Path, idmap: dict) -> tuple[dict, dict]:
    text = (kdir / "knowledge.md").read_text(encoding="utf-8") if (kdir / "knowledge.md").exists() else ""
    passages, idmap["kb"] = [], {}
    for block in re.split(r"(?m)^## ", text)[1:]:
        head, _, body = block.partition("\n")
        m = re.match(r"(KB-[0-9a-f]+)\s+(.*)", head.strip())
        src_id, title = (m.group(1), m.group(2)) if m else (head.strip(), head.strip())
        pid = f"kb_{len(passages) + 1:03d}"
        idmap["kb"][pid] = src_id
        passages.append({"id": pid, "source_doc": f"{slug(title)}.md", "title": title, "text": body.strip()})
    qs, idmap["questions"] = [], {}
    qf = kdir / "questions.csv"
    if qf.exists():
        with qf.open(encoding="utf-8", newline="") as fh:
            for i, row in enumerate(csv.DictReader(fh), 1):
                qid = f"q_{i:03d}"
                idmap["questions"][qid] = row["question_id"]
                qs.append({"id": qid, "text": row["question"]})
    return {"passages": passages}, {"questions": qs}


def conv_voice(vdir: Path) -> list[dict]:
    if not vdir.exists():
        return []
    return [{"subject": "", "body": p.read_text(encoding="utf-8").strip()} for p in sorted(vdir.glob("*.txt"))]


# ---- driver -------------------------------------------------------------------------------------------
def convert_split(src: Path, out: Path, split: str) -> dict:
    if out.exists():
        shutil.rmtree(out)
    fx, clock, idmap = src / "fixtures", Clock(), {}
    senders = rj(fx / "senders.json")
    own = next((s["email"] for s in senders.get("senders", []) if s.get("channel") == "outlook"), OWN_EMAIL)
    o = out / "fixtures"
    wj(o / "apollo.json", conv_apollo(rj(fx / "apollo.json"), clock))
    wj(o / "instantly.json", conv_instantly(rj(fx / "instantly.json"), clock))
    wj(o / "ses.json", conv_ses(rj(fx / "ses.json"), clock, idmap))
    wj(o / "zoom.json", conv_zoom(rj(fx / "zoom.json"), clock))
    wj(o / "conference.json", conv_conference(rj(fx / "conference.json"), clock))
    wj(o / "chatbot.json", conv_chatbot(rj(fx / "chatbot.json"), clock))
    wj(o / "sender_metrics.json", conv_senders(senders))
    enr = rj(fx / "enrichment.json")
    wj(o / "reference.json", {"domain_aliases": enr.get("domain_aliases", {})})
    for name in ("enrichment", "outlook"):  # passed through unchanged for reference
        if (fx / f"{name}.json").exists():
            wj(o / f"{name}.json", rj(fx / f"{name}.json"))
    threads = conv_threads(src / "threads", own, clock, idmap)
    for tid, t in threads.items():
        wj(out / "threads" / f"{tid}.json", t)
    kb, qs = conv_kb(src / "kb", idmap)
    wj(out / "kb" / "knowledge.json", kb)
    wj(out / "kb" / "questions.json", qs)
    wj(out / "voice" / "elmar_samples.json", {"samples": conv_voice(src / "voice" / "elmar")})
    wj(out / "voice" / "corporate_samples.json", {"samples": conv_voice(src / "voice" / "corporate")})
    (out / "images").mkdir(parents=True, exist_ok=True)
    for p in sorted((src / "images").glob("*")) if (src / "images").exists() else []:
        shutil.copy2(p, out / "images" / p.name)
    last = datetime.fromisoformat(clock.latest).date()
    wj(out / "meta.json", {"split": split, "source": "external", "as_of": (last + timedelta(days=1)).isoformat()})
    wj(out / "id_map.json", idmap)
    if (src / "truth").exists():
        shutil.copytree(src / "truth", out / "truth_external")
    return {"split": split, "as_of": (last + timedelta(days=1)).isoformat(), "threads": len(threads)}


def split_dirs(src: Path) -> list[tuple[str, Path]]:
    if (src / "fixtures").exists():
        return [(src.name, src)]
    return [(n, src / n) for n in ("dev", "test") if (src / n / "fixtures").exists()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--src", required=True, type=Path, help="source data dir (holds dev/ and test/)")
    ap.add_argument("--out", required=True, type=Path, help="output root, e.g. data/ext")
    a = ap.parse_args(argv)
    splits = split_dirs(a.src)
    if not splits:
        print(f"no dataset found under {a.src}", file=sys.stderr)
        return 1
    for name, d in splits:
        print(json.dumps(convert_split(d, a.out / name, name)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
