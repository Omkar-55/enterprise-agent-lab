"""One inbound support call that ends with a warm handover: the agent briefs a colleague before the caller is put through."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from .data import desk_state


@dataclass
class ToolCall:
    name: str
    args: dict
    result: dict
    is_error: bool
    ms: float


@dataclass
class Turn:
    user: str
    agent: str
    tool_calls: list[ToolCall]
    latency_ms: float
    channel: str = "caller"      # "caller", or "colleague" for the whisper line the caller can't hear


@dataclass
class HandoverCall:
    st: dict = field(default_factory=desk_state)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    ended: bool = False
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    @property
    def customer(self) -> dict | None:
        return self.st["customers"].get(self.st["account"]) if self.st["account"] else None

    def greeting(self) -> str:
        return (f"Thanks for calling {self.st['company']}, this is {self.st['agent_name']}. I'll take a few details so the "
                "specialist doesn't have to ask you again. What's your account number?")

    def caller_words(self) -> str:
        said = [t.user for t in self.turns if t.channel == "caller"] + [self.memory.get("hearing", "")]
        return " ".join(said)            # "hearing" is what the caller is saying in the turn being answered

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]
