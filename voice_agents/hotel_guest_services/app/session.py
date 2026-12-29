"""One call to the guest services line, from an in-room phone (room known) or an outside line (room None)."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .data import HOTEL, NOW, hotel_state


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
class GuestCall:
    room: str | None = "304"
    now: datetime = NOW
    hotel: dict = field(default_factory=hotel_state)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    verified: bool = False
    ended: bool = False
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    def greeting(self) -> str:
        part = "Good morning" if self.now.hour < 12 else "Good afternoon" if self.now.hour < 17 else "Good evening"
        if self.room:
            return f"{part}, {HOTEL} guest services. How can I help you in room {self.room}?"
        return f"{part}, {HOTEL} guest services. How can I help?"

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]

    def summary(self) -> dict:
        lat = [t.latency_ms for t in self.turns]
        return {"call_id": self.id, "room": self.room, "verified": self.verified, "tickets": self.hotel["tickets"],
                "folio": self.hotel["folio"], "wakeups": self.hotel["wakeups"], "messages": self.hotel["messages"],
                "turns": len(self.turns), "avg_turn_latency_ms": round(sum(lat) / len(lat), 1) if lat else 0.0}
