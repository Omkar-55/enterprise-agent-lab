"""One call to the refill line. The caller ID is the registered mobile when it matches a consumer."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .data import AGENCY, NOW, agency_state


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
    heard_as: str = ""         # the caller's words after the Hinglish normaliser


@dataclass
class RefillCall:
    caller_id: str | None = "9876501201"
    now: datetime = NOW
    books: dict = field(default_factory=agency_state)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    consumer_no: str | None = None
    ended: bool = False
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    def greeting(self) -> str:
        return f"Namaste, {AGENCY}. Gas booking ke liye boliye, ya English mein bhi baat kar sakte hain."

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]

    def summary(self) -> dict:
        b = self.books
        return {"call_id": self.id, "caller_id": self.caller_id, "consumer_no": self.consumer_no,
                "bookings": b["bookings"], "tickets": b["tickets"], "callbacks": b["callbacks"], "turns": len(self.turns)}
