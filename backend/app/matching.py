"""Matching: exact -> fuzzy -> LLM semantic. Thresholds live in config/rules.yaml (matching:).

Used to pair PFMEA rows with Control Plan rows, process-flow steps with PFMEA steps, and inspection
results with drawing characteristics. The LLM only proposes a pair with a rationale and confidence;
below the configured confidence the pair stays unmatched. It never produces numbers.
"""

import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher

from app.config import load_yaml

logger = logging.getLogger(__name__)


def cfg() -> dict:
    return load_yaml("rules")["matching"]


@dataclass
class Match:
    left: int
    right: int
    score: float
    method: str  # exact | fuzzy | llm
    rationale: str = ""


def tokens(text: str | None) -> list[str]:
    """Lower-case words with filler removed and synonyms folded to one canonical word."""
    c = cfg()
    filler, syn = set(c["filler_words"]), c["synonyms"]
    words = re.findall(r"[a-z0-9]+|ø", (text or "").lower())
    out = [syn.get(w, w) for w in words if w not in filler]
    out = out or [syn.get(w, w) for w in words]  # all filler: keep the words rather than nothing
    return list(dict.fromkeys(out))  # unique, order kept


def _tok_sim(a: str, b: str) -> float:
    return 1.0 if a == b else SequenceMatcher(None, a, b).ratio()


def text_score(a: str | None, b: str | None) -> float:
    """0..1 similarity of two names. Shared generic words (diameter, length) alone score low."""
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    if " ".join(ta) == " ".join(tb):
        return 1.0
    tf = cfg()["token_fuzzy"]
    generic = set(cfg()["generic_words"])
    shared_a = [x for x in ta if any(_tok_sim(x, y) >= tf for y in tb)]
    shared_b = [y for y in tb if any(_tok_sim(x, y) >= tf for x in ta)]
    union = len(ta) + len(tb) - min(len(shared_a), len(shared_b))
    score = min(len(shared_a), len(shared_b)) / union if union else 0.0
    if shared_a and all(x in generic for x in shared_a):
        score *= 0.5  # "bore diameter" vs "cross hole diameter" must not match on "diameter" alone
    small, big = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    if len(small) < len(big) and all(any(_tok_sim(x, y) >= tf for y in big) for x in small):
        # one name is a shortened form of the other ("Roughness" / "Surface roughness Ra"); a
        # generic-only short form ("Length") is weaker and only passes together with the step bonus
        sub = 0.5 if all(x in generic for x in small) else 0.75
        score = max(score, sub)
    return score


def assign(
    n_left: int, n_right: int, scorer: Callable[[int, int], float], threshold: float | None = None
) -> list[Match]:
    """One-to-one greedy assignment, best score first. Exact (score 1.0) is labelled exact."""
    th = cfg()["fuzzy_threshold"] if threshold is None else threshold
    scored = ((scorer(i, j), i, j) for i in range(n_left) for j in range(n_right))
    cand = sorted(scored, key=lambda t: (-t[0], t[1], t[2]))
    used_l: set[int] = set()
    used_r: set[int] = set()
    out: list[Match] = []
    for s, i, j in cand:
        if s < th:
            break
        if i in used_l or j in used_r:
            continue
        used_l.add(i)
        used_r.add(j)
        out.append(Match(i, j, s, "exact" if s >= 0.999 else "fuzzy"))
    return out


def llm_match(
    left: Sequence[str], right: Sequence[str], what: str, use_llm: bool
) -> list[Match]:
    """Ask the LLM to pair leftovers. Returns only pairs at/above llm_min_confidence. [] on any problem."""
    if not use_llm or not left or not right:
        return []
    from app import llm  # local import: keeps the rules importable without the SDK configured

    prompt = load_yaml("prompts")["semantic_match"].format(
        what=what,
        left="\n".join(f"{i}: {t}" for i, t in enumerate(left)),
        right="\n".join(f"{j}: {t}" for j, t in enumerate(right)),
    )
    try:
        data = llm.extract_json(
            prompt, '{"pairs": [{"left": 0, "right": 0, "confidence": 0.0, "rationale": "..."}]}'
        )
    except Exception:  # noqa: BLE001 - a failed LLM call means "unmatched", never a crash
        logger.exception("LLM semantic match failed")
        return []
    out: list[Match] = []
    used_l: set[int] = set()
    used_r: set[int] = set()
    for p in data.get("pairs", []) if isinstance(data, dict) else []:
        try:
            i, j, conf = int(p["left"]), int(p["right"]), float(p["confidence"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (0 <= i < len(left) and 0 <= j < len(right)) or i in used_l or j in used_r:
            continue
        if conf < cfg()["llm_min_confidence"]:
            continue
        used_l.add(i)
        used_r.add(j)
        out.append(Match(i, j, conf, "llm", str(p.get("rationale", ""))[:300]))
    return out


def match_with_llm(
    lt: Sequence[str], rt: Sequence[str], scorer: Callable[[int, int], float], what: str, use_llm: bool
) -> list[Match]:
    """exact/fuzzy first; leftovers go to the LLM (when enabled)."""
    found = assign(len(lt), len(rt), scorer)
    ml = {m.left for m in found}
    mr = {m.right for m in found}
    left_idx = [i for i in range(len(lt)) if i not in ml]
    right_idx = [j for j in range(len(rt)) if j not in mr]
    for m in llm_match([lt[i] for i in left_idx], [rt[j] for j in right_idx], what, use_llm):
        found.append(Match(left_idx[m.left], right_idx[m.right], m.score, "llm", m.rationale))
    return found
