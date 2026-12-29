"""One incident bridge call. Several people talk; the scribe listens to all of them and speaks only when asked."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .data import COMPANY, NOW, bridge_state


@dataclass
class ToolCall:
    name: str
    args: dict
    result: dict
    is_error: bool
    ms: float


@dataclass
class Turn:
    speaker: str
    user: str
    agent: str          # "" when the scribe stayed quiet
    tool_calls: list[ToolCall]
    latency_ms: float


@dataclass
class BridgeCall:
    now: datetime = NOW
    st: dict = field(default_factory=bridge_state)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    ended: bool = False
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    def greeting(self) -> str:
        i = self.st["incident"]
        return (f"Scribe here for {i['id']}. I'll keep the timeline, decisions and action items, "
                "and stay quiet unless someone says 'scribe'.")

    def tick(self, minutes: int = 1) -> None:
        self.now += timedelta(minutes=minutes)

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]

    def summary(self) -> dict:
        st = self.st
        return {"incident": st["incident"], "actions": st["actions"], "decisions": st["decisions"], "proposals": st["proposals"],
                "timeline": st["timeline"], "drafts": st["drafts"], "company": COMPANY}
