"""Minimal OpenRouter client: one OpenAI-compatible call that returns validated JSON.

OpenRouter (https://openrouter.ai) routes to many model providers with one key.
We use it for multimodal calls (image and video in, JSON out).
"""
from __future__ import annotations

import copy
import json
import os
import time
from dataclasses import dataclass

BASE_URL = "https://openrouter.ai/api/v1"


def strictify(schema: dict) -> dict:
    """Make a JSON schema acceptable for strict structured output:
    every object lists all its properties as required and allows no extras."""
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


@dataclass
class ORResponse:
    text: str
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    latency_s: float


class OpenRouterClient:
    def __init__(self, api_key: str | None = None):
        from openai import OpenAI

        key = api_key or os.getenv("OPENROUTER_API_KEY")
        if not key:
            raise RuntimeError("OPENROUTER_API_KEY is not set. Copy .env.example to .env or use --mock.")
        self.client = OpenAI(base_url=BASE_URL, api_key=key, timeout=300)

    def json_call(self, model: str, system: str, content: list[dict], schema: dict, name: str,
                  max_tokens: int = 4000, retries: int = 1) -> ORResponse:
        t0 = time.time()
        last_err: Exception | None = None
        for _ in range(retries + 1):
            resp = self.client.chat.completions.create(
                model=model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": content}],
                response_format={"type": "json_schema",
                                 "json_schema": {"name": name, "strict": True, "schema": strictify(schema)}},
                max_tokens=max_tokens,
                temperature=0.2,
                extra_body={"usage": {"include": True}},  # ask OpenRouter to return the real cost
                extra_headers={"X-Title": "enterprise-agent-lab"},
            )
            text = (resp.choices[0].message.content or "").strip()
            if text.startswith("```"):
                text = text.split("\n", 1)[1].rsplit("```", 1)[0]
            try:
                json.loads(text)
            except json.JSONDecodeError as e:  # retry once on malformed JSON
                last_err = e
                continue
            u = resp.usage
            cost = getattr(u, "cost", None)
            if cost is None and getattr(u, "model_extra", None):
                cost = u.model_extra.get("cost")
            return ORResponse(text, getattr(u, "prompt_tokens", 0) or 0, getattr(u, "completion_tokens", 0) or 0,
                              float(cost) if cost is not None else None, time.time() - t0)
        raise RuntimeError(f"Model did not return valid JSON: {last_err}")
