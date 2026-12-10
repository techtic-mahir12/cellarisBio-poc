"""Engagement events, platform enrolments, the webinar and sender metrics.

Behaviour comes from the archetype and flags of each person (world.py), drawn from fixed priors. Every event
carries its planted label (`auto`, `rule`) from the moment it is created, so truth never has to be inferred
from the generated data. Times are naive ISO datetimes; the dataset date is `as_of` (midnight).
"""

from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta

from .vocab import HUMAN_USER_AGENTS, SCANNER_IP_PREFIXES, SCANNER_USER_AGENTS

WINDOW_DAYS = 182
SES_ISSUES = 6
SEQ = ("apollo", "instantly")
BOT_TOTAL = 400
BOT_B1, BOT_B2_MSGS = 100, 12
QA_QUESTIONS = [
    "Does the reagent work with adherent and suspension cells?",
    "Can you share the validation data for GPCRs?",
    "How long does a services project take from sample receipt?",
    "Is a CDA needed before we send compounds?",
    "What readout instrument do we need for OTI?",
    "Can the assay run in 384-well format?",
    "Do you support custom target panels?",
    "Is there a published comparison with a competing readout?",
]


def _hex(rng: random.Random, n: int = 12) -> str:
    return "".join(rng.choice("0123456789abcdef") for _ in range(n))


def _human_ip(rng: random.Random) -> str:
    first = rng.choice([24, 31, 52, 73, 81, 86, 92, 104, 128, 141, 157, 176])
    return f"{first}.{rng.randint(0, 255)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}"


def _biz(rng: random.Random, day: datetime) -> datetime:
    return datetime.combine(day.date(), time(rng.randint(8, 17), rng.randint(0, 59), rng.randint(0, 59)))


class Builder:
    def __init__(
        self,
        rng: random.Random,
        people: list[dict],
        orgs: list[dict],
        campaigns: list[dict],
        records: list[dict],
        threads: dict[str, dict],
        supp: list[dict],
        as_of: date,
    ) -> None:
        self.rng, self.people, self.campaigns = rng, people, campaigns
        self.end = datetime.combine(as_of, time(0, 0))
        self.start = self.end - timedelta(days=WINDOW_DAYS)
        self.rec: dict[tuple[str, str], dict] = {}
        for r in records:  # re-imported duplicates (same person, same platform) never carry events
            self.rec.setdefault((r["pid"], r["platform"]), r)
        self.threads = threads
        self.supp = {s["pid"]: s for s in supp}
        self.sends: list[dict] = []
        self.events: list[dict] = []
        self.enrollments: list[dict] = []
        self.by_pid: dict[str, list[dict]] = {}
        issue_days = {}
        ses_ids = [c["id"] for c in campaigns if c["platform"] == "ses"]
        for j, cid in enumerate(ses_ids):
            issue_days[cid] = [
                datetime.combine(
                    (self.end - timedelta(days=165 - 28 * i - 9 * j + rng.randint(-4, 4))).date(), time(10, 0)
                )
                for i in range(SES_ISSUES)
            ]
        self.issues = issue_days

    # ------------------------------------------------------------------ sends and enrolments
    def _send(
        self, platform: str, rec: dict, p: dict, campaign: str, ts: datetime, kind: str = "seq"
    ) -> dict:
        s = {
            "platform": platform,
            "rid": rec["external_id"],
            "pid": p["pid"],
            "org_id": p["org_id"],
            "campaign": campaign,
            "msg": f"m_{_hex(self.rng, 14)}",
            "ts": ts,
            "kind": kind,
            "links": [f"lk_{_hex(self.rng, 8)}" for _ in range(4)],
            "used": False,
            "jc": rec["merge_class"] == "job_change",
            "fate": None,
        }
        self.sends.append(s)
        self.by_pid.setdefault(p["pid"], []).append(s)
        return s

    def _times(self, last_offset: float, steps: int, lo: int, hi: int) -> list[datetime]:
        t = self.end - timedelta(days=last_offset)
        out = []
        for _ in range(steps):
            if t < self.start + timedelta(days=1):
                break
            out.append(_biz(self.rng, t))
            t -= timedelta(days=self.rng.randint(lo, hi))
        return sorted(x for x in out if x < self.end - timedelta(hours=6))

    def _status(self, p: dict, platform: str, primary: bool) -> str:
        r = self.rng
        sp = self.supp.get(p["pid"])
        if not primary:
            return "completed"
        if sp and sp["platform"] == platform:
            return "paused"
        if sp:  # still live on this platform: a planted starting-state conflict for the cycle to resolve
            return "active"
        if p["archetype"] == "deal":
            if "t3_in_sequence" in p["flags"] or "reply_mid_sequence" in p["flags"]:
                return "active"
            if p["stage"] in ("Leads", "Lose", "Silent"):
                return r.choices(["active", "paused", "completed"], [30, 20, 50])[0]
            return r.choices(["paused", "completed"], [30, 70])[0]
        if "double_enrolled" in p["flags"]:
            return "active"
        if p["archetype"] == "hot":
            return "active" if r.random() < 0.9 else "paused"
        if p["archetype"] == "light_reply":
            return r.choices(["active", "paused"], [40, 60])[0]
        return r.choices(["active", "paused", "completed"], [45, 15, 40])[0]

    def _schedule(self, p: dict, platform: str, rec: dict, campaign: str, primary: bool) -> None:
        r = self.rng
        status = self._status(p, platform, primary)
        flags = p["flags"]
        if not primary:
            times = self._times(r.randint(100, 150), r.randint(3, 4), 9, 13)
        elif "reply_mid_sequence" in flags:
            reply_ts = self._reply_ts(p)
            t = reply_ts - timedelta(days=r.randint(10, 24))
            times = []
            while t < self.end - timedelta(days=1):
                times.append(_biz(r, t))
                t += timedelta(days=7)
            times = [x for x in times if x < self.end - timedelta(hours=6)]
        elif "t3_in_sequence" in flags:
            times = self._times(r.randint(2, 5), r.randint(5, 7), 6, 8)
        elif p["archetype"] == "hot":
            times = self._times(r.randint(1, 3), 18, 2, 4) + self._times(r.randint(58, 64), 5, 9, 14)
            times = sorted(set(times))
        else:
            off = {"active": r.randint(2, 12), "paused": r.randint(14, 70), "completed": r.randint(25, 110)}[
                status
            ]
            times = self._times(off, r.randint(12, 18), 7, 11)
        sp = self.supp.get(p["pid"])
        if sp and sp["platform"] == platform and times:  # opted out here: the sequence stopped part-way
            times = times[: max(1, int(len(times) * r.uniform(0.3, 0.7)))]
        for ts in times:
            self._send(platform, rec, p, campaign, ts)
        nxt = None
        if status == "active":
            nxt = (self.end + timedelta(days=r.randint(1, 4), hours=r.randint(8, 16))).isoformat(
                timespec="seconds"
            )
        self.enrollments.append(
            {
                "platform": platform,
                "rid": rec["external_id"],
                "pid": p["pid"],
                "campaign": campaign,
                "status": status,
                "next_step_at": nxt,
            }
        )

    def _reply_ts(self, p: dict) -> datetime:
        msgs = [
            m
            for m in self.threads[p["pid"]]["messages"]
            if m["direction"] == "inbound" and not m["automated"]
        ]
        return datetime.fromisoformat(msgs[-1]["sent_at"])

    def _ses(self, p: dict, rec: dict, campaign: str) -> None:
        r = self.rng
        sp = self.supp.get(p["pid"])
        stop = None
        if sp and sp["platform"] == "ses":
            stop = r.randint(1, SES_ISSUES - 2)
        for i, day in enumerate(self.issues[campaign]):
            if stop is not None and i > stop:
                break
            s = self._send(
                "ses",
                rec,
                p,
                campaign,
                day + timedelta(minutes=r.randint(0, 40), seconds=r.randint(0, 59)),
                "ses",
            )
            if stop is not None and i == stop:
                if sp["reason"] == "hard_bounce":
                    s["fate"] = "bounce"
                elif sp["reason"] == "complaint":
                    s["fate"] = "complaint"

    def build_sends(self) -> None:
        for p in self.people:
            m = p["member"]
            for platform in SEQ:
                rec = self.rec.get((p["pid"], platform))
                if rec is None or not m[platform]:
                    continue
                for k, campaign in enumerate(m[platform]):
                    self._schedule(p, platform, rec, campaign, primary=(k == 0))
            rec = self.rec.get((p["pid"], "ses"))
            if rec is not None and m["ses"]:
                self._ses(p, rec, m["ses"][0])

    # ------------------------------------------------------------------ human behaviour
    def _event(
        self,
        s: dict,
        kind: str,
        ts: datetime,
        *,
        auto: bool = False,
        rule: str | None = None,
        ua: str | None = None,
        ip: str | None = None,
        link: str | None = None,
    ) -> None:
        self.events.append(
            {
                "platform": s["platform"],
                "kind": kind,
                "ts": ts,
                "rid": s["rid"],
                "pid": s["pid"],
                "campaign": s["campaign"],
                "msg": s["msg"],
                "dts": s["ts"],
                "auto": auto,
                "rule": rule,
                "ua": ua,
                "ip": ip,
                "link": link,
                "send": s,
            }
        )

    def _human_open(self, s: dict) -> datetime:
        r = self.rng
        ts = s["ts"] + timedelta(seconds=r.randint(90, 3600 * 20))
        self._event(s, "open", ts, ua=r.choice(HUMAN_USER_AGENTS), ip=_human_ip(r))
        s["used"] = True
        return ts

    def _human_click(self, s: dict, after: datetime | None = None, link: str | None = None) -> datetime:
        r = self.rng
        base = (
            max(after + timedelta(seconds=30), s["ts"] + timedelta(seconds=90))
            if after
            else s["ts"] + timedelta(seconds=r.randint(120, 3600 * 24))
        )
        self._event(
            s,
            "click",
            base,
            ua=r.choice(HUMAN_USER_AGENTS),
            ip=_human_ip(r),
            link=link or r.choice(s["links"]),
        )
        s["used"] = True
        return base

    def behave(self) -> None:
        r = self.rng
        for p in self.people:
            sends = [s for s in self.by_pid.get(p["pid"], []) if not s["jc"] and s["fate"] is None]
            ok = [s for s in sends if s["ts"] <= self.end - timedelta(days=3)]
            arch = p["archetype"]
            if "reply_mid_sequence" in p["flags"] and ok:
                rts = self._reply_ts(p)
                prior = [s for s in sends if s["platform"] in SEQ and s["ts"] < rts]
                if prior:
                    s = prior[-1]
                    self._event(s, "reply", rts, ua=None, ip=None)
                    s["used"] = True
            if arch == "cold":
                n = r.choices([0, 1, 2], [35, 35, 30])[0]
            elif arch == "light_reply":
                n = r.randint(2, 4)
            elif arch == "webinar_attendee":
                n = r.randint(1, 4)
            elif arch in ("webinar_noshow", "deal"):
                n = r.choices([0, 1, 2], [40, 40, 20])[0]
            elif arch == "chatbot_lead":
                n = r.randint(0, 3)
            else:
                n = 0
            if arch == "hot":
                self._behave_hot(p, ok)
                continue
            for s in r.sample(ok, min(n, len(ok))):
                self._human_open(s)
            if arch == "light_reply" and ok:
                cand = [s for s in ok if s["platform"] in SEQ] or ok
                s = r.choice(cand)
                self._event(
                    s,
                    "reply",
                    s["ts"] + timedelta(hours=r.randint(20, 70), minutes=r.randint(0, 59)),
                    ua=None,
                    ip=None,
                )
                s["used"] = True
            if arch == "webinar_attendee" and ok and r.random() < 0.6:
                s = r.choice([x for x in ok if x["platform"] == "ses"] or ok)
                self._human_click(s, self._human_open(s) if not s["used"] else None)
            if arch == "chatbot_lead" and ok and r.random() < 0.3:
                s = r.choice(ok)
                self._human_click(s, None)
        for s in self.sends:  # job-change second records: cold-like, at most one open
            if s["jc"] and s["fate"] is None and s["ts"] <= self.end - timedelta(days=3) and r.random() < 0.1:
                self._human_open(s)

    def _behave_hot(self, p: dict, ok: list[dict]) -> None:
        r = self.rng
        recent = [s for s in ok if s["ts"] >= self.end - timedelta(days=45)]
        n = r.randint(8, 12)
        picks = r.sample(recent, min(n, len(recent)))
        for s in picks:
            o = self._human_open(s)
            self._human_click(s, o)
        extra = n - len(picks)
        for s in r.sample(picks, extra) if extra > 0 else []:  # a second click, other link, hours later
            first = [e for e in self.events if e["msg"] == s["msg"] and e["kind"] == "click"][0]
            link = next(x for x in s["links"] if x != first["link"])
            self._event(
                s,
                "click",
                first["ts"] + timedelta(hours=r.randint(2, 20)),
                ua=r.choice(HUMAN_USER_AGENTS),
                ip=_human_ip(r),
                link=link,
            )
        for s in ok:
            if not s["used"] and r.random() < 0.35:
                self._human_open(s)

    # ------------------------------------------------------------------ planted bot patterns
    def bots(self) -> dict[str, int]:
        r = self.rng
        counts = {"B1": 0, "B2": 0, "B3": 0, "B4": 0}
        cold = [
            p
            for p in self.people
            if p["archetype"] == "cold" and not p["flags"] and p["pid"] not in self.supp
        ]
        other = [
            p
            for p in self.people
            if p["archetype"] in ("light_reply", "webinar_attendee", "webinar_noshow", "chatbot_lead", "deal")
            and p["pid"] not in self.supp
            and not p["flags"]
        ]
        targets = r.sample(cold, round(len(cold) * 0.4)) + r.sample(other, 40)
        target_ids = {p["pid"] for p in targets}
        self._b4([p for p in self.people if p["archetype"] in ("cold", "deal") and not p["flags"]], counts)
        pool = [
            s
            for pid in sorted(target_ids)
            for s in self.by_pid.get(pid, [])
            if not s["used"]
            and not s["jc"]
            and s["fate"] is None
            and s["ts"] < self.end - timedelta(minutes=30)
        ]
        r.shuffle(pool)

        def take() -> dict | None:
            while pool:
                s = pool.pop()
                if not s["used"]:
                    s["used"] = True
                    return s
            return None

        ua = lambda: r.choice(HUMAN_USER_AGENTS)
        for _ in range(BOT_B1):  # B1: click within 10 s of delivery
            s = take()
            self._event(
                s,
                "click",
                s["ts"] + timedelta(seconds=r.randint(1, 9)),
                auto=True,
                rule="B1",
                ua=ua(),
                ip=_human_ip(r),
                link=r.choice(s["links"]),
            )
            counts["B1"] += 1
        for k in range(BOT_B2_MSGS):  # B2: 3-4 distinct links inside one clock minute, later than 10 s
            s = take()
            n_links = 3 + k % 2
            minute = (s["ts"] + timedelta(seconds=90)).replace(second=0, microsecond=0)
            secs = sorted(r.sample(range(2, 57), n_links))
            for link, sec in zip(s["links"][:n_links], secs, strict=True):
                self._event(
                    s,
                    "click",
                    minute + timedelta(seconds=sec),
                    auto=True,
                    rule="B2",
                    ua=ua(),
                    ip=_human_ip(r),
                    link=link,
                )
                counts["B2"] += 1
        want = BOT_TOTAL - sum(counts.values())
        while counts["B3"] < want:  # B3: scanner user agent and/or scanner IP range
            s = take()
            n = min(r.choice([1, 1, 2]), want - counts["B3"])
            for j in range(n):
                scan_ua, scan_ip = r.random() < 0.7, r.random() < 0.5
                if not scan_ua and not scan_ip:
                    scan_ua = True
                kind = "open" if j == 0 and r.random() < 0.45 else "click"
                self._event(
                    s,
                    kind,
                    s["ts"] + timedelta(seconds=r.randint(15, 1200) + 700 * j),
                    auto=True,
                    rule="B3",
                    ua=r.choice(SCANNER_USER_AGENTS) if scan_ua else ua(),
                    ip=(r.choice(SCANNER_IP_PREFIXES) + str(r.randint(1, 254))) if scan_ip else _human_ip(r),
                    link=s["links"][j] if kind == "click" else None,
                )
                counts["B3"] += 1
        return counts

    def _b4(self, targets: list[dict], counts: dict[str, int]) -> None:
        """B4: >=3 recipients of one organisation open one message in the same second, nothing after."""
        r = self.rng
        groups: dict[str, dict[str, dict]] = {}
        for p in targets:
            for s in self.by_pid.get(p["pid"], []):
                if (
                    s["used"]
                    or s["jc"]
                    or s["fate"]
                    or s["ts"] > self.end - timedelta(days=2)
                    or p["pid"] in self.supp
                ):
                    continue
                groups.setdefault(p["org_id"], {}).setdefault(p["pid"], s)
        keys = sorted(k for k, v in groups.items() if len(v) >= 3)
        r.shuffle(keys)
        for key in keys[:8]:
            members = list(groups[key].values())
            r.shuffle(members)
            members = members[:4]
            t0 = members[0]["ts"]
            shared = f"m_{_hex(r, 14)}"
            for s in members:
                s["ts"] = t0 + timedelta(seconds=r.randint(0, 600))
                s["msg"] = shared
                s["used"] = True
            sec = max(s["ts"] for s in members) + timedelta(seconds=r.randint(30, 300))
            for s in members:
                self._event(
                    s, "open", sec, auto=True, rule="B4", ua=r.choice(HUMAN_USER_AGENTS), ip=_human_ip(r)
                )
                counts["B4"] += 1

    # ------------------------------------------------------------------ assemble
    def finish(self) -> list[dict]:
        out = list(self.events)
        for s in self.sends:
            if s["fate"] == "bounce":
                out.append(
                    {
                        "platform": "ses",
                        "kind": "bounce",
                        "ts": s["ts"],
                        "rid": s["rid"],
                        "pid": s["pid"],
                        "campaign": s["campaign"],
                        "msg": s["msg"],
                        "dts": s["ts"],
                        "auto": False,
                        "rule": None,
                        "ua": None,
                        "ip": None,
                        "link": None,
                        "send": s,
                    }
                )
                continue
            out.append(
                {
                    "platform": s["platform"],
                    "kind": "delivered",
                    "ts": s["ts"],
                    "rid": s["rid"],
                    "pid": s["pid"],
                    "campaign": s["campaign"],
                    "msg": s["msg"],
                    "dts": s["ts"],
                    "auto": False,
                    "rule": None,
                    "ua": None,
                    "ip": None,
                    "link": None,
                    "send": s,
                }
            )
            if s["fate"] == "complaint":
                out.append(
                    {
                        "platform": "ses",
                        "kind": "complaint",
                        "ts": s["ts"] + timedelta(hours=self.rng.randint(1, 20)),
                        "rid": s["rid"],
                        "pid": s["pid"],
                        "campaign": s["campaign"],
                        "msg": s["msg"],
                        "dts": s["ts"],
                        "auto": False,
                        "rule": None,
                        "ua": None,
                        "ip": None,
                        "link": None,
                        "send": s,
                    }
                )
        for e in out:
            e["dts"] = e["send"]["ts"]  # B4 restamping moves a send after its events were drafted
            e["msg"] = e["send"]["msg"]
            del e["send"]
        out.sort(key=lambda e: (e["ts"], e["platform"], e["rid"], e["kind"]))
        return out


def build_zoom(
    rng: random.Random, people: list[dict], records: list[dict], supp: list[dict], as_of: date
) -> dict:
    start = datetime.combine(as_of - timedelta(days=41), time(15, 0))
    suppressed = {s["pid"] for s in supp}
    rec = {(r["pid"], r["platform"]): r for r in records}
    regs, parts, qa = [], [], []
    attendees = [p for p in people if p["archetype"] == "webinar_attendee"]
    noshows = [p for p in people if p["archetype"] == "webinar_noshow"]
    askers = {p["pid"] for p in rng.sample([p for p in attendees if p["pid"] not in suppressed], 8)}
    for p in attendees + noshows:
        r = rec[(p["pid"], "zoom")]
        regs.append({"rid": r["external_id"], "pid": p["pid"], "rec": r})
        if p in attendees:
            minutes = rng.randint(9, 58)
            join = start + timedelta(minutes=rng.randint(0, 12), seconds=rng.randint(0, 59))
            parts.append(
                {
                    "rid": r["external_id"],
                    "pid": p["pid"],
                    "email": r["email"],
                    "join": join,
                    "leave": join + timedelta(minutes=minutes),
                    "minutes": minutes,
                }
            )
            if p["pid"] in askers:
                qa.append(
                    {
                        "rid": r["external_id"],
                        "pid": p["pid"],
                        "email": r["email"],
                        "question": rng.choice(QA_QUESTIONS),
                        "time": start + timedelta(minutes=rng.randint(15, 50)),
                    }
                )
    return {"start": start, "registrants": regs, "participants": parts, "qa": qa}


def build_sender_metrics(rng: random.Random, senders: list[dict]) -> list[dict]:
    """Mock 30-day metrics per sending domain. The unhealthy domain is a planted parameter."""
    unhealthy = "cellarisbio-labs.example"
    out = []
    for s in senders:
        for d in s["domains"]:
            bad = d == unhealthy
            sent = rng.randint(1500, 2900) if s["id"] != "elmar" else rng.randint(300, 500)
            bounce = rng.uniform(0.07, 0.09) if bad else rng.uniform(0.006, 0.027)
            compl = rng.uniform(0.004, 0.006) if bad else rng.uniform(0.0002, 0.0012)
            out.append(
                {
                    "domain": d,
                    "sender": s["id"],
                    "sent_30d": sent,
                    "bounce_rate": round(bounce, 4),
                    "complaint_rate": round(compl, 4),
                    "planted_unhealthy": bad,
                }
            )
    return out


def build_events(
    rng: random.Random,
    people: list[dict],
    orgs: list[dict],
    campaigns: list[dict],
    records: list[dict],
    threads: dict[str, dict],
    supp: list[dict],
    as_of: date,
) -> dict:
    b = Builder(rng, people, orgs, campaigns, records, threads, supp, as_of)
    b.build_sends()
    b.behave()
    counts = b.bots()
    events = b.finish()
    return {"events": events, "enrollments": b.enrollments, "bot_counts": counts}
