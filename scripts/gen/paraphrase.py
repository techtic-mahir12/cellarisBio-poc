"""Checks for LLM-paraphrased thread messages (pure functions; no API calls, no database).

A rewritten body must keep the facts a deal tracker depends on (addresses, numbers, product names, quoted lines,
signature and disclaimer) and must actually differ from the template wording. `check_rewrite` returns a list of
problems; an empty list means the rewrite is acceptable to the automatic gate. The meaning check is a separate
judge call (see scripts/paraphrase_threads.py)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from rapidfuzz import fuzz

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
NUMBER_RE = re.compile(r"\d[\d.,:/-]*\d|\d")
PRODUCTS = ("MICRO-TAG® Reagents", "MICRO-TAG® Services", "MICRO-TAG", "OTI")


@dataclass
class Parts:
    new_lines: list[str]  # the message's own text (greeting, paragraphs, sign-off, signer lines)
    quoted: list[str]  # lines starting with the quote marker
    tail: str  # signature separator and everything after it (disclaimer), kept verbatim

    @property
    def new_text(self) -> str:
        return "\n".join(self.new_lines).strip()


def split_body(body: str, cfg: dict) -> Parts:
    marker = cfg.get("disclaimer_marker", "-- ")
    quote = cfg.get("keep_lines_starting_with", ">")
    lines = body.split("\n")
    cut = next((i for i, ln in enumerate(lines) if ln.rstrip("\n") == marker.rstrip() or ln == marker), None)
    head, tail = (lines, "") if cut is None else (lines[:cut], "\n".join(lines[cut:]))
    return Parts(
        new_lines=[ln for ln in head if not ln.startswith(quote)],
        quoted=[ln for ln in head if ln.startswith(quote)],
        tail=tail,
    )


def _last_nonempty(lines: list[str]) -> str:
    return next((ln.strip() for ln in reversed(lines) if ln.strip()), "")


def check_rewrite(original: str, rewrite: object, cfg: dict) -> list[str]:
    """Problems with `rewrite` relative to `original` (empty list = passes the automatic gate)."""
    if not isinstance(rewrite, str) or not rewrite.strip():
        return ["empty or non-text rewrite"]
    problems: list[str] = []
    o, n = split_body(original, cfg), split_body(rewrite, cfg)
    missing_mail = sorted(set(EMAIL_RE.findall(original)) - set(EMAIL_RE.findall(rewrite)))
    if missing_mail:
        problems.append(f"email address changed or dropped: {missing_mail}")
    plain = "\n".join(o.new_lines)
    missing_num = sorted(set(NUMBER_RE.findall(plain)) - set(NUMBER_RE.findall(rewrite)))
    if missing_num:
        problems.append(f"number or date changed or dropped: {missing_num}")
    for p in PRODUCTS:
        if p in plain and p not in rewrite:
            problems.append(f"product name dropped: {p}")
            break
    lost_quotes = [q for q in o.quoted if q not in n.quoted]
    if lost_quotes:
        problems.append(f"quoted line changed or dropped: {lost_quotes[0][:60]!r}")
    if o.tail and not rewrite.rstrip().endswith(o.tail.rstrip()):
        problems.append("signature separator or disclaimer changed")
    if _last_nonempty(o.new_lines) != _last_nonempty(n.new_lines):
        problems.append("signer line changed")
    a, b = o.new_text, n.new_text
    if a and b:
        ratio = len(b) / len(a)
        if not (cfg.get("min_len_ratio", 0.5) <= ratio <= cfg.get("max_len_ratio", 2.0)):
            problems.append(f"length ratio {ratio:.2f} outside the allowed range")
        if len(a) >= cfg.get("min_chars_for_similarity", 40):
            sim = similarity(a, b)
            if sim > cfg.get("max_similarity", 85):
                problems.append(f"too close to the template wording (similarity {sim:.0f})")
    return problems


def similarity(a: str, b: str) -> float:
    """rapidfuzz ratio, 0-100, case-insensitive, on the message's own text."""
    return float(fuzz.ratio(a.lower(), b.lower()))


def own_text_similarity(original: str, rewrite: str, cfg: dict) -> float:
    return similarity(split_body(original, cfg).new_text, split_body(rewrite, cfg).new_text)
