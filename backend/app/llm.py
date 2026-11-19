import json
import re

from anthropic import Anthropic

from app.config import settings


class LLMNotConfiguredError(RuntimeError):
    pass


def _client() -> Anthropic:
    if not settings.anthropic_api_key:
        raise LLMNotConfiguredError("ANTHROPIC_API_KEY is not set. Add it to .env.")
    return Anthropic(api_key=settings.anthropic_api_key)


def complete(prompt: str, system: str | None = None, max_tokens: int = 1024) -> str:
    """Send a single prompt and return the text reply."""
    kwargs = {"system": system} if system else {}
    msg = _client().messages.create(
        model=settings.llm_model,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
        **kwargs,
    )
    return "".join(block.text for block in msg.content if block.type == "text")


def extract_json(prompt: str, schema_hint: str, system: str | None = None) -> dict:
    """Ask for JSON matching schema_hint and return it parsed."""
    full = f"{prompt}\n\nReply with ONLY valid JSON matching this schema:\n{schema_hint}"
    text = complete(full, system=system)
    match = re.search(r"\{.*\}|\[.*\]", text, re.DOTALL)
    if not match:
        raise ValueError(f"No JSON found in model reply: {text[:200]}")
    return json.loads(match.group(0))
