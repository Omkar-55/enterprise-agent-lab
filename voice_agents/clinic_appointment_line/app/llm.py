"""One OpenAI-compatible client for any provider: OpenRouter (default), DeepSeek, or a local server.

OpenRouter gives one key for many models (DeepSeek, Gemini, Claude, Llama, ...), which makes
it easy to compare models on the same eval suite. Set LLM_PROVIDER to switch.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

PROVIDERS = {
    # name: (base_url, api key env var, default model)
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "deepseek/deepseek-v4.1-flash"),
    "deepseek": ("https://api.deepseek.com", "DEEPSEEK_API_KEY", "deepseek-flash"),
    # Any OpenAI-compatible server, e.g. Ollama at http://localhost:11434/v1 or vLLM
    "custom": (os.getenv("LLM_BASE_URL", "http://localhost:11434/v1"), "LLM_API_KEY", "qwen3:8b"),
}


@dataclass
class LLMConfig:
    provider: str
    base_url: str
    api_key: str
    model: str
    extra_body: dict


def detect_provider() -> str | None:
    """First provider with a key set, unless LLM_PROVIDER says otherwise."""
    forced = os.getenv("LLM_PROVIDER")
    if forced:
        return forced
    for name in ("openrouter", "deepseek"):
        if os.getenv(PROVIDERS[name][1]):
            return name
    if os.getenv("LLM_BASE_URL"):
        return "custom"
    return None


def load_config(provider: str | None = None) -> LLMConfig:
    provider = provider or detect_provider()
    if provider not in PROVIDERS:
        raise RuntimeError("No LLM configured. Set OPENROUTER_API_KEY or DEEPSEEK_API_KEY in .env, or use the offline mode.")
    base_url, key_env, default_model = PROVIDERS[provider]
    if provider == "custom":
        base_url = os.getenv("LLM_BASE_URL", base_url)
    api_key = os.getenv(key_env, "not-needed" if provider == "custom" else "")
    if not api_key:
        raise RuntimeError(f"{key_env} is not set.")
    extra = json.loads(os.getenv("LLM_EXTRA_BODY", "{}") or "{}")
    return LLMConfig(provider, base_url, api_key, os.getenv("LLM_MODEL", default_model), extra)


def make_client(cfg: LLMConfig):
    from openai import OpenAI  # lazy import so offline mode needs nothing

    headers = {"X-Title": "enterprise-agent-lab"} if cfg.provider == "openrouter" else None
    return OpenAI(base_url=cfg.base_url, api_key=cfg.api_key, default_headers=headers, timeout=30, max_retries=2)


def to_openai_tools(schemas: list[dict]) -> list[dict]:
    """Our tool specs use the JSON-schema `input_schema` shape; OpenAI-style APIs want `function.parameters`."""
    return [
        {"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}}
        for t in schemas
    ]
