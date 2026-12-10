"""Knowledge retrieval for the chatbot (M7) and drafting (M6).

Deterministic hashed TF-IDF embeddings (pure Python, no network, no model download) stored as JSON in
`KbChunk.embedding`; cosine similarity is computed in Python. The Postgres + pgvector build swaps ONLY
`JsonRetriever` (same `Retriever` protocol): store the vector in a `vector` column and order by `<=>`.

Also holds two tiny shared helpers (`load_cfg`, `norm_email`) used by the other B3a modules.
"""

from __future__ import annotations

import json
import math
import re
import zlib
from pathlib import Path
from typing import Protocol

import yaml
from sqlalchemy.orm import Session

from app.models import KbChunk
from app.tenancy import add, tq

DIMS = 1 << 20  # hashed feature space; sparse vectors keep collisions negligible
_STOP = frozenset(
    "a an and are as at be been by can could do does did for from get give gets has have how i if in into is "
    "it its me my of on or our so some than that the their them then there these they this those to us we "
    "what when where which who whom why will with would you your about also any "
    "need needs want wants make makes made use used using like kind kinds sort tell show".split()
)
_REPO = Path(__file__).resolve().parents[3]


def load_cfg(name: str) -> dict:
    """Config through `app.config_store` when present, else read `config/<name>.yaml` directly."""
    try:
        from app import config_store

        return config_store.get(name)
    except (ImportError, AttributeError, FileNotFoundError):
        path = _REPO / "config" / f"{name}.yaml"
        return yaml.safe_load(path.read_text()) or {} if path.exists() else {}


def norm_email(email: str) -> str:
    """Lower-case and strip a `+tag` from the local part (shared rule, section 3)."""
    email = (email or "").strip().lower()
    if "@" not in email:
        return email
    local, domain = email.rsplit("@", 1)
    return f"{local.split('+', 1)[0]}@{domain}"


def _stem(tok: str) -> str:
    if tok.endswith("ies") and len(tok) > 4:
        return tok[:-3] + "y"
    if tok.endswith(("sses", "xes", "ches", "shes")):
        return tok[:-2]
    if tok.endswith("s") and not tok.endswith(("ss", "us", "is")) and len(tok) > 3:
        tok = tok[:-1]
    for suf in ("ing", "ed", "er", "ly"):
        if tok.endswith(suf) and len(tok) - len(suf) >= 3:
            stem = tok[: -len(suf)]
            return stem[:-1] if stem[-1] == stem[-2] else stem
    return tok


_SYN: dict[str, str] | None = None


def _synonyms() -> dict[str, str]:
    """stem -> canonical stem, from the `synonyms` groups in config/chatbot.yaml (generic domain terms)."""
    global _SYN
    if _SYN is None:
        _SYN = {}
        for group in (load_cfg("chatbot").get("synonyms") or []):
            stems = [_stem(w.lower()) for w in group]
            for st in stems:
                _SYN[st] = stems[0]
    return _SYN


def clear_cache() -> None:
    global _SYN
    _SYN = None


def content_terms(text: str) -> list[str]:
    """Lower-case stemmed, synonym-folded content words (stop words removed)."""
    syn = _synonyms()
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in _STOP:
            continue
        st = _stem(w)
        out.append(syn.get(st, st))
    return out


def tokens(text: str) -> list[str]:
    """Content terms plus adjacent-pair bigrams."""
    words = content_terms(text)
    return words + [f"{a}_{b}" for a, b in zip(words, words[1:], strict=False)]


def _bucket(tok: str) -> int:
    return zlib.crc32(tok.encode()) % DIMS


def _doc_freq(texts: list[str]) -> dict[int, int]:
    df: dict[int, int] = {}
    for t in texts:
        for b in {_bucket(x) for x in tokens(t)}:
            df[b] = df.get(b, 0) + 1
    return df


def _embed(text: str, df: dict[int, int], n_docs: int, boost_first: bool = False) -> dict[int, float]:
    """Sparse L2-normalised sublinear TF-IDF vector over hashed unigram + bigram features."""
    counts: dict[int, float] = {}
    for tok in tokens(text):
        counts[_bucket(tok)] = counts.get(_bucket(tok), 0) + 1
    if boost_first:  # the first sentence usually names the topic of a passage
        first = re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0]
        for tok in tokens(first):
            counts[_bucket(tok)] = counts.get(_bucket(tok), 0) + 0.5
    vec = {
        b: (1 + math.log(c)) * (math.log((1 + n_docs) / (1 + df.get(b, 0))) + 1.0) for b, c in counts.items()
    }
    norm = math.sqrt(sum(w * w for w in vec.values()))
    return {b: w / norm for b, w in vec.items()} if norm else vec


def _cosine(a: dict[int, float], b: dict[int, float]) -> float:
    if len(b) < len(a):
        a, b = b, a
    return sum(w * b.get(i, 0.0) for i, w in a.items())


def coverage(question: str, passage: str) -> float:
    """Fraction of the question's distinct content terms that occur in the passage (0..1)."""
    q = set(content_terms(question))
    return len(q & set(content_terms(passage))) / len(q) if q else 0.0


class Retriever(Protocol):
    def retrieve(self, text: str, k: int = 3) -> list[tuple[KbChunk, float]]: ...


def _doc_text(source_doc: str, text: str) -> str:
    """Passage text plus its document title words (title boost: 'oti_workflow.md' -> 'oti workflow')."""
    title = re.sub(r"\.\w+$", "", source_doc or "").replace("_", " ").replace("-", " ")
    return f"{text} {title}"


def expand_query(text: str, cfg: dict | None = None) -> str:
    """Add generic intent terms (e.g. a 'what is X' question also asks for the overview passage)."""
    cfg = cfg or load_cfg("chatbot")
    extra = [
        " ".join(rule.get("add", []))
        for rule in cfg.get("query_expansion", [])
        if re.search(rule["pattern"], text, re.I)
    ]
    return " ".join([text, *extra])


def _products(text: str, cfg: dict) -> set[str]:
    low = text.lower()
    return {
        name
        for name, words in (cfg.get("product_terms") or {}).items()
        if any(re.search(rf"\b{re.escape(w)}\b", low) for w in words)
    }


def _product_factor(question_products: set[str], passage_products: set[str], cfg: dict) -> float:
    """Prefer passages about the product the visitor names; demote passages about other products."""
    if not question_products:
        return 1.0
    pen = float((cfg.get("retrieval") or {}).get("product_penalty", 0.7))
    missing = len(question_products - passage_products) if passage_products else 0
    extra = len(passage_products - question_products)
    return pen ** (missing + extra)


class JsonRetriever:
    """Embeddings as JSON lists on `KbChunk.embedding`; cosine in Python. The pgvector swap point."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def retrieve(self, text: str, k: int = 3) -> list[tuple[KbChunk, float]]:
        chunks = list(self.db.scalars(tq(KbChunk).order_by(KbChunk.id)))
        if not chunks:
            return []
        cfg = load_cfg("chatbot")
        docs = [_doc_text(c.source_doc, c.text) for c in chunks]
        df = _doc_freq(docs)
        q = _embed(expand_query(text, cfg), df, len(chunks))
        qp = _products(text, cfg)
        scored = []
        for c, doc in zip(chunks, docs, strict=True):
            v = {int(i): w for i, w in c.embedding} if c.embedding else _embed(doc, df, len(chunks), True)
            sim = _cosine(q, v)
            scored.append((c, sim * _product_factor(qp, _products(c.text, cfg), cfg)))
        scored.sort(key=lambda cs: (-cs[1], cs[0].id))
        return scored[:k]


def load_knowledge(db: Session, dataset_dir: str | Path) -> int:
    """Read `kb/knowledge.json` into KbChunk rows (idempotent by passage id) and (re)embed. Returns count."""
    data = json.loads((Path(dataset_dir) / "kb" / "knowledge.json").read_text())
    passages = data["passages"]
    existing = {c.external_id: c for c in db.scalars(tq(KbChunk))}
    for p in passages:
        row = existing.get(p["id"])
        if row is None:
            row = add(db, KbChunk(source_doc=p.get("source_doc", ""), external_id=p["id"], text=p["text"]))
            existing[p["id"]] = row
        else:
            row.source_doc, row.text = p.get("source_doc", ""), p["text"]
    db.flush()
    chunks = list(existing.values())
    docs = [_doc_text(c.source_doc, c.text) for c in chunks]
    df = _doc_freq(docs)
    for c, doc in zip(chunks, docs, strict=True):
        c.embedding = [[i, round(w, 6)] for i, w in _embed(doc, df, len(chunks), True).items()]
    db.flush()
    return len(passages)


def retrieve(db: Session, text: str, k: int = 3) -> list[tuple[KbChunk, float]]:
    return JsonRetriever(db).retrieve(text, k)
