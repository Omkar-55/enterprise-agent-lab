"""One voice debrief after a sales meeting: the rep talks, the agent turns it into a CRM update and reads it back."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from .data import crm_state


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


@dataclass
class DebriefCall:
    st: dict = field(default_factory=crm_state)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    ended: bool = False
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    def greeting(self) -> str:
        return f"Hi {self.st['rep']['first']}. Which account was the meeting with, and how did it go?"

    def rep_words(self) -> str:
        return " ".join([t.user for t in self.turns] + [self.memory.get("hearing", "")])

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]
