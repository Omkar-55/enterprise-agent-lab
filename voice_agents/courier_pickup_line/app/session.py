"""One call to the courier's pickup line. The caller ID picks up saved addresses."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .data import COMPANY, NOW, courier_state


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
class PickupCall:
    caller_id: str | None = "9845012345"
    now: datetime = NOW
    st: dict = field(default_factory=courier_state)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    ended: bool = False
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    def greeting(self) -> str:
        c = self.st["customers"].get(self.caller_id or "")
        hi = f"Hi {c['name'].split()[0]}, " if c else ""
        return f"{COMPANY} pickups. {hi}do you want to send a parcel, track one, or change a pickup?"

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]

    def summary(self) -> dict:
        st = self.st
        return {"call_id": self.id, "bookings": st["bookings"], "cancellations": st["cancellations"], "reschedules": st["reschedules"],
                "issues": st["issues"], "freight_callbacks": st["freight_callbacks"], "turns": len(self.turns)}
