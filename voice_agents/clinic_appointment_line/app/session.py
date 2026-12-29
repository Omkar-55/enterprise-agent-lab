"""One call to the clinic's appointment line. The caller ID is the phone number on file, shared by a family."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .data import CLINIC, NOW, clinic_state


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
class ClinicCall:
    caller_id: str | None = "9900033011"
    now: datetime = NOW
    st: dict = field(default_factory=clinic_state)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    patient_id: str | None = None        # whose appointment this call is about, once verified
    ended: bool = False
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    def greeting(self) -> str:
        return f"{CLINIC}. If this is an emergency, please hang up and call 112. How can I help?"

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]

    def summary(self) -> dict:
        st = self.st
        return {"call_id": self.id, "patient_id": self.patient_id, "bookings": st["bookings"], "cancellations": st["cancellations"],
                "emergencies": st["emergencies"], "registrations": st["registrations"], "messages": st["messages"], "turns": len(self.turns)}
