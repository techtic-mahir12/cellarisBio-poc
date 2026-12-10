"""Email threads written from scenario templates. The stage is set by the scenario script, never by a rule.

Each template variant is (text, direct). `direct` variants use the anchor words a keyword reader would look
for; the rest say the same thing in other words, so a simple reader cannot score 100% by construction.
The share of indirect wording is fixed here, up front, and not tuned to any engine result.
"""

from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta

from .vocab import PRODUCT_HINTS

V: dict[str, list[tuple[str, bool]]] = {
    "intro_out": [
        ("I'm reaching out because your work on {focus} looks like a good fit for {product}.", True),
        ("Your recent publication on {focus} caught my eye; {product} may help your team at {org}.", True),
        ("We help screening groups working on {focus}. Would a short call about {product} be useful?", True),
        ("I lead outreach for CellarisBio and thought {product} could be relevant to {org}.", True),
        ("Would it make sense to compare notes on {focus}? {product} has been used for similar questions.", True),
        ("Quick introduction: CellarisBio builds tools for teams like yours at {org}.", True),
    ],
    "followup_out": [
        ("Following up on my note below; happy to send a short overview of {product}.", True),
        ("Just checking whether {product} is of interest for the work at {org}.", True),
        ("A brief reminder in case my earlier message got buried.", True),
        ("Sharing one more resource on {product} in case it helps.", True),
    ],
    "interest_in": [
        ("Thanks for getting in touch. We are planning a screen next quarter and need a better readout; "
         "please tell me more about {product}.", True),
        ("This is timely. We have a project on {focus} and some budget set aside for new tools.", True),
        ("Interesting. Could you explain how {product} would fit a project like ours?", True),
        ("We are evaluating options for the {focus} work and would like to understand {product}.", True),
        ("Yes, we have a need here. We run about 40 compounds a month and our current readout is limited.", True),
        ("Good timing. The group has funding for a platform decision by the summer; send details.", False),
        ("Your message landed on a live problem for us. How would a pilot work in practice?", False),
        ("We are weighing a couple of approaches for the next phase of our programme. Keen to hear yours.", False),
    ],
    "answer_out": [
        ("Happy to explain: {product} lets you read out activity directly. I can share a short deck.", True),
        ("Thanks for the context. I'll send a summary of how {product} handles this and a few references.", True),
        ("Great, I will put together a short note on how we would approach your project.", True),
        ("Understood; let me share a worked example from a similar group.", False),
    ],
    "cda_request_in": [
        ("Before we go further, could you send over your CDA so our legal team can review it?", True),
        ("Please send your standard confidentiality agreement; we cannot share sequence data without one.", True),
        ("Our office needs a signed NDA in place first. Can you send yours?", True),
        ("Could you send the confidentiality paperwork? Legal will not let us discuss the target otherwise.", False),
        ("We need something signed on non-disclosure before I can share more detail.", False),
    ],
    "cda_sent_out": [
        ("Attached is our CDA for signature. Once it is countersigned we can discuss the target in detail.", True),
        ("I have sent the CDA to your legal contact via e-signature; please let me know if it does not arrive.", True),
        ("Please find our standard confidentiality agreement attached for your review.", True),
        ("I've sent over the paperwork that lets us talk openly about the project.", False),
    ],
    "cda_signed_in": [
        ("The CDA is signed and attached; please countersign when you can.", True),
        ("Legal has approved the CDA and it is now under signature on our side.", True),
        ("We have returned the signed agreement. Looking forward to the next step.", False),
    ],
    "proposal_sent_out": [
        ("Please find attached our proposal for the {focus} work, including scope and a quote.", True),
        ("I have attached a quote for {product} covering the compounds you described.", True),
        ("Attached is the proposal with timelines and pricing for your review.", True),
        ("As discussed, here is the commercial offer for the project, with scope and fees.", False),
        ("I have put the full project plan and costs in the attached document.", False),
    ],
    "proposal_ack_in": [
        ("Thanks for the proposal; we will review it internally and come back to you.", True),
        ("Received the quote, thank you. Passing it to our procurement team.", True),
        ("Got the document. We will read it through this week.", False),
    ],
    "negotiate_in": [
        ("The price is above what we budgeted. Is there any room on the fee for a larger batch?", True),
        ("We like the scope but would need a volume discount and a later start date.", True),
        ("Could you adjust the terms on payment? Our finance team wants net 60.", True),
        ("The timing does not work for us as written; could you start in the second quarter instead?", True),
        ("We can only commit to half the compounds this year. Can the offer be reshaped?", False),
        ("Our funding body caps spend per item well below this. What can you do?", False),
    ],
    "counter_out": [
        ("I can offer a 10% volume discount and a start date in April. Does that work?", True),
        ("Let me check what flexibility we have on the terms and revert tomorrow.", True),
        ("We can split the work into two phases to fit your budget.", False),
    ],
    "acceptance_in": [
        ("We are happy to accept the proposal. Our purchase order {po} is attached.", True),
        ("Good news: approval came through and we are proceeding. PO {po} follows today.", True),
        ("Please treat this as our acceptance; the signed agreement is attached.", True),
        ("The team has the green light. Send over the paperwork and we will start.", False),
        ("We have decided to go ahead with you for the full programme.", False),
    ],
    "confirm_out": [
        ("Thank you. We will confirm the kick-off date and send onboarding details.", True),
        ("Wonderful news; I will set up the project team and share a schedule.", True),
    ],
    "decline_in": [
        ("After careful review we have decided to go with another vendor and will not be proceeding.", True),
        ("Thank you for the effort, but we have chosen a competitor for this work.", True),
        ("We are not going ahead with this; the project has been cancelled on our side.", True),
        ("Unfortunately the budget was reallocated and we have to decline.", True),
        ("We have settled on a different route for this study, so we will pass.", False),
        ("The group has picked an in-house approach; no need to follow up on this one.", False),
    ],
    "thanks_out": [
        ("Understood, and thank you for the update. Please keep us in mind for future projects.", True),
        ("Thanks for letting me know; I'll stay in touch in case plans change.", True),
    ],
    "ooo_in": [
        ("Automatic reply: I am out of the office until next week with limited access to email.", True),
        ("Out of office: I will respond when I return on the 14th.", True),
    ],
    # Planted ambiguous endings (stage per the scenario script, flagged ambiguous in truth).
    "revisit_q2": [
        ("This is interesting, but let's revisit in Q2 once our priorities settle.", True),
        ("Not the right moment. Could we pick this up again in Q2?", True),
        ("We may come back to this later in the year; hard to say right now.", True),
    ],
    "cda_mentioned": [
        ("We might need a CDA at some point, but I have not raised it with legal yet.", True),
        ("A confidentiality agreement could be needed down the line; nothing to send for now.", True),
        ("CDA is probably something we will want eventually, but not yet.", True),
    ],
    "budget_wait": [
        ("We are waiting on budget approval and may or may not proceed with this.", True),
        ("The proposal looks fine, but whether we go ahead depends on a funding decision.", True),
        ("Still undecided; we may proceed if the grant comes through.", True),
    ],
}
GREETINGS = ["Hi {first},", "Hello {first},", "Dear {first},", "Hi {first} -", "{first},"]
SIGN_OUT = ["Best,\nElmar", "Kind regards,\nElmar", "Thanks,\nElmar", "Best regards,\nElmar Hartmann"]
SIGN_IN = ["Best,\n{first} {last}", "Regards,\n{first}", "{first} {last}\n{title}, {org}", "Thanks,\n{first}"]
DISCLAIMER = "-- \nThis email may contain confidential information intended only for the named recipient."
PATHS = {  # (step, direction) in order
    "Leads": [("intro_out", "o"), ("followup_out", "o")],
    "Qualify": [("intro_out", "o"), ("interest_in", "i"), ("answer_out", "o")],
    "Sign CDA": [("intro_out", "o"), ("interest_in", "i"), ("answer_out", "o")],  # + a CDA step, see _steps_for
    "Proposal": [("intro_out", "o"), ("interest_in", "i"), ("answer_out", "o"), ("cda_sent_out", "o"),
                 ("cda_signed_in", "i"), ("proposal_sent_out", "o"), ("proposal_ack_in", "i")],
    "Negotiate": [("intro_out", "o"), ("interest_in", "i"), ("cda_sent_out", "o"), ("cda_signed_in", "i"),
                  ("proposal_sent_out", "o"), ("negotiate_in", "i"), ("counter_out", "o"), ("negotiate_in", "i")],
    "Win": [("intro_out", "o"), ("interest_in", "i"), ("proposal_sent_out", "o"), ("negotiate_in", "i"),
            ("counter_out", "o"), ("acceptance_in", "i"), ("confirm_out", "o")],
    "Lose": [("intro_out", "o"), ("interest_in", "i"), ("answer_out", "o"), ("proposal_sent_out", "o"),
             ("decline_in", "i"), ("thanks_out", "o")],
}
SILENT_BASE = ["Qualify", "Proposal", "Negotiate"]


def _expand(step: str, rng: random.Random) -> str:
    return rng.choice(V[step])[0]


def _is_inbound(step: str, direction: str) -> bool:
    return direction == "i"


def build_thread(rng: random.Random, person: dict, org: dict, thread_id: str, as_of: date) -> dict:
    """One deal thread for `person`. Returns the thread with `stage_truth` and `ambiguous`."""
    stage, ambiguous = person["stage"], person["ambiguous"]
    steps = _steps_for(rng, stage, ambiguous)
    # --- dates: choose the date of the last meaningful inbound, then walk backwards.
    last_in_age = _last_inbound_age(rng, stage, ambiguous)
    n = len(steps)
    gaps = [rng.randint(1, 9) for _ in range(n)]
    last_meaningful = max((i for i, (s, d) in enumerate(steps) if _is_inbound(s, d) and s != "ooo_in"), default=n - 1)
    ts_by_idx: dict[int, datetime] = {}
    anchor = datetime.combine(as_of - timedelta(days=last_in_age), time(rng.randint(8, 17), rng.randint(0, 59)))
    ts_by_idx[last_meaningful] = anchor
    for i in range(last_meaningful - 1, -1, -1):
        ts_by_idx[i] = ts_by_idx[i + 1] - timedelta(days=gaps[i + 1], hours=rng.randint(0, 6))
    for i in range(last_meaningful + 1, n):  # only our own follow-ups after the last inbound message
        ts_by_idx[i] = ts_by_idx[i - 1] + timedelta(days=rng.randint(1, 2), hours=rng.randint(0, 5))
    overshoot = max(ts_by_idx.values()) - datetime.combine(as_of, time(0, 0))
    if overshoot > timedelta(0):  # never later than the dataset date
        for i in ts_by_idx:
            ts_by_idx[i] -= overshoot + timedelta(hours=1)
    contact_email = person["email"]
    sender_email = "elmar@cellarisbio.example"
    ctx = {"first": person["first"], "last": person["last"], "title": person["title"], "org": org["name"],
           "focus": person["focus"], "product": rng.choice(PRODUCT_HINTS[person["deal_type"]]),
           "po": f"PO-{rng.randint(10000, 99999)}"}
    messages, prev_body = [], ""
    for i, (step, direction) in enumerate(steps):
        inbound = _is_inbound(step, direction) or step == "ooo_in"
        text = _expand(step, rng).format(**ctx)
        body = _compose(rng, text, ctx, inbound, prev_body)
        automated = step == "ooo_in"
        messages.append({
            "id": f"{thread_id}-m{i + 1:02d}", "thread_id": thread_id,
            "from": contact_email if inbound else sender_email, "to": sender_email if inbound else contact_email,
            "sent_at": ts_by_idx[i].isoformat(timespec="seconds"),
            "direction": "inbound" if inbound else "outbound", "automated": automated,
            "subject": f"{person['focus'].split()[0].title()} screening and CellarisBio",
            "body": body,
        })
        prev_body = text
    return {"thread_id": thread_id, "deal_type": person["deal_type"], "contact_email": contact_email,
            "subject": messages[0]["subject"], "messages": messages,
            "_truth": {"stage": stage, "ambiguous": bool(ambiguous), "ambiguous_kind": ambiguous}}


def _steps_for(rng: random.Random, stage: str, ambiguous: str | None) -> list[tuple[str, str]]:
    if ambiguous == "revisit_q2":
        return [("intro_out", "o"), ("interest_in", "i"), ("answer_out", "o"), ("revisit_q2", "i")]
    if ambiguous == "cda_not_sent":
        return [("intro_out", "o"), ("interest_in", "i"), ("answer_out", "o"), ("cda_mentioned", "i")]
    if ambiguous == "budget_wait":
        return PATHS["Proposal"][:6] + [("budget_wait", "i")]
    if stage == "Old clients":
        base = PATHS["Win"]
    elif stage == "Silent":
        base = PATHS[rng.choice(SILENT_BASE)]
        # The path ends on an inbound message, then only our own nudges follow.
        cut = max(i for i, (_s, d) in enumerate(base) if d == "i")
        base = base[: cut + 1] + [("followup_out", "o")] * rng.randint(1, 2)
    elif stage == "Leads":
        base = PATHS["Leads"][:1] + [("followup_out", "o")] * rng.randint(0, 2)
    else:
        base = PATHS[stage]
    steps = list(base)
    if stage == "Sign CDA":  # the contact asks for a CDA, or we send ours
        steps.append(rng.choice([("cda_request_in", "i"), ("cda_sent_out", "o")]))
    if rng.random() < 0.08 and stage not in ("Leads",):  # an out-of-office note in the middle
        steps.insert(rng.randint(1, len(steps) - 1), ("ooo_in", "i"))
    return steps


def _last_inbound_age(rng: random.Random, stage: str, ambiguous: str | None) -> int:
    if stage == "Silent":
        return rng.randint(75, 160)
    if stage == "Old clients":
        return rng.randint(15 * 30, 30 * 30)
    if stage == "Win":
        return rng.randint(10, 200)
    if stage == "Lose":
        return rng.randint(10, 150)
    if stage == "Leads":
        return rng.randint(40, 110)
    return rng.randint(12, 45)  # active deals: last inbound well inside the 60-day Silent window


def _compose(rng: random.Random, text: str, ctx: dict, inbound: bool, prev: str) -> str:
    greeting = rng.choice(GREETINGS).format(first="Elmar" if inbound else ctx["first"])
    parts = [greeting, "", text]
    if rng.random() < 0.35 and prev:  # a quoted copy of the earlier message
        parts += ["", "> " + prev.split(".")[0].strip() + "."]
    if rng.random() < 0.06 and prev:  # a forwarded message
        parts += ["", "---------- Forwarded message ----------", "From: a colleague", "", prev]
    parts += ["", (rng.choice(SIGN_IN).format(**ctx) if inbound else rng.choice(SIGN_OUT))]
    if rng.random() < 0.7:
        parts += ["", DISCLAIMER]
    return "\n".join(parts)
