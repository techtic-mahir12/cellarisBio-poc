"""LLM access. Modes: openai (real SDK), offline (no LLM; callers use rules), stub (tests)."""

from __future__ import annotations

import base64
import json
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from openai import OpenAI
from sqlalchemy.orm import Session

from app import config_store
from app.config import settings


class LLMNotConfiguredError(RuntimeError):
    pass


_stub: Callable[[str, str, str], dict] | None = None
_prefetched: dict[tuple[str, str, str, str], tuple[str, int, int, int]] = {}


def set_stub(fn: Callable[[str, str, str], dict] | None) -> None:
    """Install a test function `(purpose, system, prompt) -> dict`; None removes it."""
    global _stub
    _stub = fn


def mode() -> str:
    """Effective mode: "openai" | "offline" | "stub" (env LLM_MODE=auto|openai|offline|stub)."""
    if _stub is not None:
        return "stub"
    want = (settings.llm_mode or "auto").lower()
    if want == "stub":
        return "offline"  # no stub function installed
    if want == "openai":
        return "openai" if settings.openai_api_key else "offline"
    if want == "offline":
        return "offline"
    return "openai" if settings.openai_api_key else "offline"


def available() -> bool:
    return mode() in ("openai", "stub")


def _model() -> str:
    return config_store.get("llm").get("model") or settings.llm_model


def _client() -> OpenAI:
    if not settings.openai_api_key:
        raise LLMNotConfiguredError("OPENAI_API_KEY is not set. Add it to .env.")
    return OpenAI(api_key=settings.openai_api_key)


def complete(prompt: str, system: str | None = None, max_tokens: int = 1024) -> str:
    """Send a single prompt and return the text reply."""
    messages = ([{"role": "system", "content": system}] if system else []) + [
        {"role": "user", "content": prompt}
    ]
    resp = _client().chat.completions.create(
        model=_model(), max_completion_tokens=max_tokens, messages=messages
    )
    return resp.choices[0].message.content or ""


def parse_json(text: str) -> dict:
    """Strict parse of a model reply: pure JSON, or JSON in a code fence; the result must be an object."""
    s = text.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", s, re.DOTALL)
    if fence:
        s = fence.group(1)
    try:
        data = json.loads(s)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Model reply is not valid JSON ({exc}): {text[:200]!r}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Model reply JSON is not an object: {text[:200]!r}")
    return data


def extract_json(prompt: str, schema_hint: str, system: str | None = None) -> dict:
    """Ask for JSON matching schema_hint and return it parsed."""
    full = f"{prompt}\n\nReply with ONLY valid JSON matching this schema:\n{schema_hint}"
    text = complete(full, system=system)
    match = re.search(r"\{.*\}|\[.*\]", text, re.DOTALL)
    if not match:
        raise ValueError(f"No JSON found in model reply: {text[:200]}")
    return json.loads(match.group(0))


def _log_call(db: Session, purpose: str, md: str, tin: int, tout: int, ms: int) -> None:
    from app.models import LlmCall
    from app.tenancy import add

    prices = config_store.get("llm", db).get("prices", {})
    cost = (tin * prices.get("input_per_mtok", 0.0) + tout * prices.get("output_per_mtok", 0.0)) / 1_000_000
    add(
        db,
        LlmCall(
            purpose=purpose,
            model=md,
            mode=mode(),
            tokens_in=tin,
            tokens_out=tout,
            cost_usd=cost,
            latency_ms=ms,
        ),
    )


def call_json(
    purpose: str,
    system: str,
    prompt: str,
    schema_hint: str,
    db: Session | None = None,
    images: list[bytes] | None = None,
) -> dict:
    """One LLM call returning a JSON object. Raises LLMNotConfiguredError when offline (no db write)."""
    m = mode()
    if m == "offline":
        raise LLMNotConfiguredError("LLM is not configured (offline mode); use the rule-based path.")
    cfg = config_store.get("llm", db)
    full = f"{prompt}\n\nReply with ONLY a valid JSON object matching this schema:\n{schema_hint}"
    start = time.perf_counter()
    tin = tout = 0
    if m == "stub":
        assert _stub is not None
        data = _stub(purpose, system, prompt)
        if not isinstance(data, dict):
            raise ValueError("stub must return a dict")
        tin, tout = (len(system) + len(full)) // 4, len(json.dumps(data)) // 4
    else:
        key = (purpose, system, prompt, schema_hint)
        got = _prefetched.pop(key, None) if not images else None
        if got is None:
            got = _request(system, full, cfg, images)
        text, tin, tout, ms = got
        if db is not None:  # log even when parsing fails
            _log_call(db, purpose, _model(), tin, tout, ms)
        return parse_json(text)
    if db is not None:
        _log_call(db, purpose, "stub", tin, tout, int((time.perf_counter() - start) * 1000))
    return data


def clear_prefetch() -> None:
    _prefetched.clear()


def _request(
    system: str, full: str, cfg: dict, images: list[bytes] | None = None
) -> tuple[str, int, int, int]:
    """One network call: (reply text, tokens in, tokens out, latency ms). Safe to run from worker threads."""
    start = time.perf_counter()
    content: list[dict] = [
        {
            "type": "image_url",
            "image_url": {"url": f"data:{_media_type(img)};base64,{base64.b64encode(img).decode()}"},
        }
        for img in (images or [])
    ]
    content.append({"type": "text", "text": full})
    resp = _client().chat.completions.create(
        model=_model(),
        max_completion_tokens=int(cfg.get("max_tokens", 2048)),
        temperature=float(cfg.get("temperature", 0)),
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": content}],
    )
    ms = int((time.perf_counter() - start) * 1000)
    return resp.choices[0].message.content or "", resp.usage.prompt_tokens, resp.usage.completion_tokens, ms


def prefetch_json(calls: list[tuple[str, str, str, str]], workers: int | None = None) -> int:
    """Run independent `call_json` requests (purpose, system, prompt, schema_hint) in parallel and keep the
    raw replies, so the following serial `call_json` calls with the same arguments return at once and are
    logged normally. A failed request is simply not kept: the serial call repeats it and handles the error."""
    if mode() != "openai" or not calls:
        return 0
    cfg = config_store.get("llm")
    n = int(workers or cfg.get("parallel_calls", 8))

    def one(call: tuple[str, str, str, str]) -> None:
        purpose, system, prompt, schema_hint = call
        full = f"{prompt}\n\nReply with ONLY a valid JSON object matching this schema:\n{schema_hint}"
        try:
            _prefetched[call] = _request(system, full, cfg)
        except Exception:  # noqa: BLE001 - left to the serial path
            return

    with ThreadPoolExecutor(max_workers=max(1, n)) as pool:
        list(pool.map(one, calls))
    return len(_prefetched)


def _media_type(img: bytes) -> str:
    if img[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if img[:4] == b"RIFF":
        return "image/webp"
    return "image/png"
