"""One booking call."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from .data import CENTRE, Shop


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
class BookingCall:
    shop: Shop = field(default_factory=Shop)
    now_hour: int = 11                    # simulated time of the call on DEMO_TODAY
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    reg: str | None = None
    offered: dict = field(default_factory=dict)
    booked: dict | None = None
    cancelled: str | None = None
    handoff: dict | None = None
    ended: bool = False
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    def greeting(self) -> str:
        return f"Thanks for calling {CENTRE}. This call is recorded. Could you tell me your car's registration number?"

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]

    def summary(self) -> dict:
        lat = [t.latency_ms for t in self.turns]
        outcome = "booked" if self.booked else "cancelled" if self.cancelled else "advisor_callback" if self.handoff else "no_booking"
        return {"call_id": self.id, "registration": self.reg, "outcome": outcome, "booking": self.booked,
                "cancelled": self.cancelled, "handoff": self.handoff, "turns": len(self.turns),
                "tool_calls": len(self.all_tool_calls()), "avg_turn_latency_ms": round(sum(lat) / len(lat), 1) if lat else 0.0}
