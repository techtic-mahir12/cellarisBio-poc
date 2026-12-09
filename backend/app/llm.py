import json
import re

from openai import OpenAI

from app.config import settings


class LLMNotConfiguredError(RuntimeError):
    pass


def _client() -> OpenAI:
    if not settings.openai_api_key:
        raise LLMNotConfiguredError("OPENAI_API_KEY is not set. Add it to .env.")
    return OpenAI(api_key=settings.openai_api_key)


def complete(prompt: str, system: str | None = None, max_tokens: int = 1024) -> str:
    """Send a single prompt and return the text reply."""
    messages = [{"role": "system", "content": system}] if system else []
    messages.append({"role": "user", "content": prompt})
    resp = _client().chat.completions.create(
        model=settings.llm_model, max_completion_tokens=max_tokens, messages=messages
    )
    return resp.choices[0].message.content or ""


def extract_json(prompt: str, schema_hint: str, system: str | None = None, max_tokens: int = 1024) -> dict:
    """Ask for JSON matching schema_hint and return it parsed."""
    full = f"{prompt}\n\nReply with ONLY valid JSON matching this schema:\n{schema_hint}"
    text = complete(full, system=system, max_tokens=max_tokens)
    match = re.search(r"\{.*\}|\[.*\]", text, re.DOTALL)
    if not match:
        raise ValueError(f"No JSON found in model reply: {text[:200]}")
    return json.loads(match.group(0))
