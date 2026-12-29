"""Provider-neutral "give me JSON that matches this schema" call.

The demos only need one LLM capability: turn a user message (plus context)
into a small JSON plan that matches a schema. Keeping that behind one function
lets you swap providers with an env var and compare them on the same evals.

    LLM_PROVIDER=openrouter # OPENROUTER_API_KEY (OpenAI-compatible, any model)
    LLM_PROVIDER=deepseek   # DEEPSEEK_API_KEY (OpenAI-compatible)
    LLM_PROVIDER=anthropic  # ANTHROPIC_API_KEY (or `ant auth login`)
    LLM_PROVIDER=gemini     # GEMINI_API_KEY
    LLM_PROVIDER=openai     # OPENAI_API_KEY
    LLM_PROVIDER=mock       # deterministic rules, no key, no network

If LLM_PROVIDER is unset, the first key found picks the provider
(OpenRouter, then DeepSeek), otherwise mock.

SDKs are imported lazily, so mock mode needs none of them installed.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Any

DEFAULT_MODELS = {
    "openrouter": "deepseek/deepseek-v4.1-flash",
    "deepseek": "deepseek-flash",
    "anthropic": "claude-opus-5-6",
    "gemini": "gemini-3.5-flash",
    "openai": "gpt-6.2-sol",
}


class LLMError(RuntimeError):
    pass


@dataclass
class LLMCall:
    """One logged call, surfaced in the demo's inspector panel."""
    provider: str
    model: str
    latency_ms: int
    ok: bool
    note: str = ""


@dataclass
class LLM:
    provider: str
    model: str
    calls: list[LLMCall] = field(default_factory=list)

    @property
    def is_mock(self) -> bool:
        return self.provider == "mock"

    def complete_json(self, system: str, user: str, schema: dict) -> dict:
        if self.is_mock:
            raise LLMError("mock provider has no model; callers use their rule-based path")
        started = time.monotonic()
        try:
            fn = {"anthropic": _anthropic, "gemini": _gemini, "openai": _openai,
                  "openrouter": _openrouter, "deepseek": _deepseek}[self.provider]
            out = fn(self.model, system, user, schema)
            self.calls.append(LLMCall(self.provider, self.model, _ms(started), True))
            return out
        except Exception as exc:  # surfaced to the UI, never swallowed silently
            self.calls.append(LLMCall(self.provider, self.model, _ms(started), False, str(exc)[:200]))
            raise LLMError(f"{self.provider} call failed: {exc}") from exc


def get_llm() -> LLM:
    provider = os.getenv("LLM_PROVIDER", "").strip().lower()
    if not provider:
        provider = ("openrouter" if os.getenv("OPENROUTER_API_KEY")
                    else "deepseek" if os.getenv("DEEPSEEK_API_KEY") else "mock")
    if provider not in ("mock", *DEFAULT_MODELS):
        raise LLMError(f"Unknown LLM_PROVIDER '{provider}'. Use one of: mock, {', '.join(DEFAULT_MODELS)}.")
    model = os.getenv("LLM_MODEL") or DEFAULT_MODELS.get(provider, "rules")
    return LLM(provider=provider, model=model)


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _loads(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"):]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise LLMError("model did not return a JSON object")
    return json.loads(text[start:end + 1])


# --------------------------------------------------------------------------
# Providers
# --------------------------------------------------------------------------

def _anthropic(model: str, system: str, user: str, schema: dict) -> dict:
    import anthropic  # official SDK

    client = anthropic.Anthropic()
    kwargs: dict[str, Any] = dict(
        model=model,
        max_tokens=16000,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
    )
    try:
        # Server-side fallback re-runs a declined request on another model.
        response = client.beta.messages.create(
            betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs
        )
    except TypeError:
        # Older SDK without the fallbacks parameter.
        response = client.messages.create(**kwargs)
    if response.stop_reason != "end_turn":  # refusal, max_tokens, schema_enforcement_failed
        raise LLMError(f"no usable output (stop_reason={response.stop_reason})")
    text = next(b.text for b in reversed(response.content) if b.type == "text")
    return json.loads(text)


def _gemini(model: str, system: str, user: str, schema: dict) -> dict:
    from google import genai

    client = genai.Client()  # reads GEMINI_API_KEY
    response = client.models.generate_content(
        model=model,
        contents=user,
        config={
            "system_instruction": system,
            "response_format": {"text": {"mime_type": "application/json", "schema": schema}},
        },
    )
    return _loads(response.text)


def _openai(model: str, system: str, user: str, schema: dict) -> dict:
    from openai import OpenAI

    return _chat_json(OpenAI(), model, system, user, schema)  # reads OPENAI_API_KEY


def _openrouter(model: str, system: str, user: str, schema: dict) -> dict:
    from openai import OpenAI

    client = OpenAI(
        base_url=os.getenv("LLM_BASE_URL") or "https://openrouter.ai/api/v1",  # LLM_BASE_URL: a stand-in, for tests
        api_key=_need("OPENROUTER_API_KEY"),
        default_headers={"X-Title": "enterprise-agent-lab"},
    )
    return _chat_json(client, model, system, user, schema)


def _deepseek(model: str, system: str, user: str, schema: dict) -> dict:
    from openai import OpenAI

    client = OpenAI(base_url=os.getenv("LLM_BASE_URL") or "https://api.deepseek.com", api_key=_need("DEEPSEEK_API_KEY"))
    return _chat_json(client, model, system, user, schema)


def _need(var: str) -> str:
    value = os.getenv(var)
    if not value:
        raise LLMError(f"{var} is not set")
    return value


def _chat_json(client: Any, model: str, system: str, user: str, schema: dict) -> dict:
    """OpenAI-compatible chat call in JSON mode. The schema goes in the prompt
    (JSON mode is the widely supported option); callers validate the result."""
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system + "\n\nReply with one JSON object matching this JSON Schema:\n"
             + json.dumps(schema)},
            {"role": "user", "content": user},
        ],
        response_format={"type": "json_object"},
    )
    return _loads(response.choices[0].message.content or "")
