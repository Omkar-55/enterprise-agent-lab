"""One small client for OpenAI-compatible multimodal APIs: DeepSeek (default) and OpenRouter.

Both speak the Chat Completions format, so the only differences are the base URL,
the key, how structured output is requested, and how cost is reported.
"""
from __future__ import annotations

import copy
import json
import os
import time
from dataclasses import dataclass

PROVIDERS = {
    "deepseek": {
        "base_url": "https://api.deepseek.com",
        "key_env": "DEEPSEEK_API_KEY",
        "default_model": "deepseek-flash",
        # DeepSeek supports response_format json_object (not json_schema), so the schema goes in the prompt.
        # Thinking is off: these are extraction tasks, and thinking tokens would multiply cost and latency.
        "extra_body": {"thinking": {"type": "disabled"}},
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "key_env": "OPENROUTER_API_KEY",
        "default_model": "deepseek/deepseek-v4.1-flash",  # pinned: the "-latest" alias may resolve to text-only
        "extra_body": {"usage": {"include": True}},  # OpenRouter returns the real cost
    },
    # Any other OpenAI-compatible endpoint, e.g. a local stand-in used to test the live evals:
    # LLM_PROVIDER=custom LLM_BASE_URL=http://127.0.0.1:8790 LLM_API_KEY=anything
    "custom": {
        "base_url": "",
        "key_env": "LLM_API_KEY",
        "default_model": "deepseek-flash",
        "extra_body": {},
    },
}

# USD per 1M tokens: (input cache miss, input cache hit, output). Used when the API does not return a cost.
# DeepSeek: https://api-docs.deepseek.com/quick_start/pricing (peak rates; off-peak is half). Dec 2026.
PRICES = {
    "deepseek-flash": (0.30, 0.006, 1.20),
    "deepseek/deepseek-v4.1-flash": (0.30, 0.006, 1.20),
    "google/gemini-3.5-flash": (1.50, 1.50, 9.00),
    "google/gemini-3.5-flash-lite": (0.30, 0.30, 2.50),
}


def estimate_cost(model: str, miss: int, hit: int, out: int) -> float | None:
    if model not in PRICES:
        return None
    a, b, c = PRICES[model]
    return (miss * a + hit * b + out * c) / 1e6


def strictify(schema: dict) -> dict:
    """Strict JSON-schema mode: every object lists all its properties as required, no extras."""
    s = copy.deepcopy(schema)

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                node["required"] = list(node["properties"].keys())
                node["additionalProperties"] = False
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(s)
    return s


def supports_json_schema(provider: str, model: str) -> bool:
    """json_schema on OpenRouter only for model families known to support it; else JSON object mode."""
    return provider == "openrouter" and model.startswith(("google/", "openai/", "anthropic/"))


@dataclass
class LLMResponse:
    text: str
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    latency_s: float


class ChatClient:
    def __init__(self, provider: str = "deepseek", api_key: str | None = None):
        from openai import OpenAI

        if provider not in PROVIDERS:
            raise ValueError(f"Unknown provider {provider!r}; use one of {list(PROVIDERS)}")
        cfg = PROVIDERS[provider]
        key = api_key or os.getenv(cfg["key_env"])
        if not key:
            raise RuntimeError(f"{cfg['key_env']} is not set. Copy .env.example to .env, or run with --mock.")
        base_url = os.getenv("LLM_BASE_URL") or cfg["base_url"]   # the live-run tool can point every demo elsewhere
        if not base_url:
            raise RuntimeError("LLM_PROVIDER=custom needs LLM_BASE_URL.")
        self.provider = provider
        self.cfg = cfg
        self.client = OpenAI(base_url=base_url, api_key=key, timeout=float(os.getenv("LLM_TIMEOUT", "300")),
                             max_retries=int(os.getenv("LLM_MAX_RETRIES", "2")))

    def json_call(self, model: str, system: str, content: list[dict], schema: dict, name: str,
                  max_tokens: int = 4000, retries: int = 1) -> LLMResponse:
        t0 = time.time()
        if supports_json_schema(self.provider, model):
            response_format = {"type": "json_schema",
                               "json_schema": {"name": name, "strict": True, "schema": strictify(schema)}}
        else:
            response_format = {"type": "json_object"}
            system = (f"{system}\n\nReturn only one JSON object, no prose and no code fences. "
                      f"It must match this JSON schema:\n{json.dumps(schema)}")
        last_err: Exception | None = None
        for _ in range(retries + 1):
            resp = self.client.chat.completions.create(
                model=model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": content}],
                response_format=response_format,
                max_tokens=max_tokens,
                temperature=0.2,
                extra_body=self.cfg["extra_body"],
            )
            text = (resp.choices[0].message.content or "").strip()
            if text.startswith("```"):
                text = text.split("\n", 1)[1].rsplit("```", 1)[0]
            try:
                json.loads(text)
            except json.JSONDecodeError as e:  # empty or cut-off JSON: retry once
                last_err = e
                continue
            u = resp.usage
            extra = getattr(u, "model_extra", None) or {}
            hit = extra.get("prompt_cache_hit_tokens") or 0
            pin = getattr(u, "prompt_tokens", 0) or 0
            pout = getattr(u, "completion_tokens", 0) or 0
            cost = getattr(u, "cost", None) or extra.get("cost")
            if cost is None:
                cost = estimate_cost(model, pin - hit, hit, pout)
            return LLMResponse(text, pin, pout, float(cost) if cost is not None else None, time.time() - t0)
        raise RuntimeError(f"Model did not return valid JSON after {retries + 1} tries: {last_err}")


def pick_provider(explicit: str | None = None) -> str | None:
    """deepseek if DEEPSEEK_API_KEY is set, else openrouter, else gemini; None if no key at all."""
    if explicit:
        return explicit
    if os.getenv("LLM_PROVIDER") in PROVIDERS:
        return os.getenv("LLM_PROVIDER")
    if os.getenv("DEEPSEEK_API_KEY"):
        return "deepseek"
    if os.getenv("OPENROUTER_API_KEY"):
        return "openrouter"
    if os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"):
        return "gemini"
    return None
