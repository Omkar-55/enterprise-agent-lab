"""One call to the IT service desk's voice line."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .data import COMPANY, NOW, directory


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
class DeskCall:
    now: datetime = NOW
    org: dict = field(default_factory=directory)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    employee_id: str | None = None     # who the caller says they are
    verified: bool = False             # MFA push approved on that employee's registered device
    ended: bool = False
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    def greeting(self) -> str:
        return f"{COMPANY} IT service desk. What can I help with? Please tell me your employee ID too."

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]

    def summary(self) -> dict:
        o = self.org
        return {"call_id": self.id, "employee_id": self.employee_id, "verified": self.verified, "tickets": o["tickets"],
                "incidents": o["incidents"], "access_requests": o["access_requests"], "resets": o["resets"],
                "unlocks": o["unlocks"], "revoked": o["revoked"], "turns": len(self.turns)}
