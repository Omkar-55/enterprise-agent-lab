"""Run Claude on the browser toolset with the SDK tool runner.

Defaults chosen for back-office automation:
- `claude-opus-5-6` with adaptive thinking at `medium` effort (raise to `high` for messy portals).
- Server-side model fallbacks on, so a safety-classifier false positive doesn't become an outage.
- Progress notes streamed as short summaries (`display: "updates"`) so an operator can follow along.
"""

from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass, field
from typing import Any

DEFAULT_MODEL = os.environ.get("CUA_MODEL", "claude-opus-5-6")
BETAS = ["server-side-fallback-2026-07-01", "thinking-display-updates-2026-08-18"]


@dataclass
class AgentRun:
    final_text: str = ""
    stop_reason: str | None = None
    turns: int = 0
    tool_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0
    transcript: list[Any] = field(default_factory=list)
    request_tokens: list[int] = field(default_factory=list)  # estimated input tokens of each model call


def run_agent(
    *,
    browser: Any,
    system: str,
    task: str,
    extra_tools: list[Any] | None = None,
    model: str = DEFAULT_MODEL,
    effort: str = "medium",
    max_iterations: int = 40,
    verbose: bool = True,
) -> AgentRun:
    import anthropic

    client = anthropic.Anthropic()
    started = time.monotonic()
    run = AgentRun()
    runner = client.beta.messages.tool_runner(
        model=model,
        max_tokens=16000,
        system=system,
        tools=[browser, *(extra_tools or [])],
        messages=[{"role": "user", "content": task}],
        thinking={"type": "adaptive", "display": "updates"},
        output_config={"effort": effort},
        betas=BETAS,
        fallbacks="default",
        max_iterations=max_iterations,
    )
    for message in runner:
        run.turns += 1
        run.transcript.append(message)
        run.stop_reason = message.stop_reason
        usage = getattr(message, "usage", None)
        if usage:
            run.input_tokens += (usage.input_tokens or 0) + (getattr(usage, "cache_read_input_tokens", 0) or 0)
            run.output_tokens += usage.output_tokens or 0
        for block in message.content:
            if block.type == "thinking" and getattr(block, "thinking", ""):
                _log(verbose, f"  · {block.thinking.strip()[:200]}")
            elif block.type == "text" and block.text.strip():
                run.final_text = block.text
                _log(verbose, f"  claude: {block.text.strip()[:400]}")
            elif block.type == "tool_use":
                run.tool_calls += 1
                _log(verbose, f"  → {block.name} {_brief(block.input)}")
        if message.stop_reason == "refusal":
            details = getattr(message, "stop_details", None)
            raise RuntimeError(f"Claude declined this request ({getattr(details, 'category', 'unknown')}).")
    run.seconds = round(time.monotonic() - started, 1)
    return run


def _brief(data: dict[str, Any]) -> str:
    text = ", ".join(f"{k}={v!r}" for k, v in data.items() if k != "tab_id")
    return text[:140]


def _log(verbose: bool, line: str) -> None:
    if verbose:
        print(line, file=sys.stderr)
