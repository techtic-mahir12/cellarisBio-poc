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


def complete(prompt: str, system: str | None = None, max_tokens: int = 1024, json_mode: bool = False) -> str:
    """Send a single prompt and return the text reply. json_mode forces a valid JSON object reply."""
    messages = [{"role": "system", "content": system}] if system else []
    messages.append({"role": "user", "content": prompt})
    extra = {"response_format": {"type": "json_object"}} if json_mode else {}
    resp = _client().chat.completions.create(
        model=settings.llm_model, max_completion_tokens=max_tokens, messages=messages, temperature=0, **extra
    )
    return resp.choices[0].message.content or ""


def parse_json_reply(text: str) -> dict | list:
    """Parse a model reply: strips ```json fences and surrounding prose. Raises ValueError if not JSON."""
    body = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text.strip())
    match = re.search(r"\{.*\}|\[.*\]", body, re.DOTALL)
    if not match:
        raise ValueError(f"No JSON found in model reply: {text[:200]}")
    return json.loads(match.group(0))


def extract_json(prompt: str, schema_hint: str, system: str | None = None, max_tokens: int = 1024) -> dict:
    """Ask for a JSON object matching schema_hint and return it parsed (JSON mode on the API side)."""
    full = f"{prompt}\n\nReply with ONLY a valid JSON object matching this schema:\n{schema_hint}"
    return parse_json_reply(complete(full, system=system, max_tokens=max_tokens, json_mode=True))
