"""One first-notice-of-loss call to the motor claims line."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .data import INSURER, NOW, books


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
class ClaimCall:
    now: datetime = NOW
    books: dict = field(default_factory=books)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    policy_no: str | None = None
    details: dict = field(default_factory=dict)      # what has been captured about the incident
    review_flags: list[str] = field(default_factory=list)   # internal only, never spoken
    ended: bool = False
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    def greeting(self) -> str:
        return f"{INSURER} motor claims. Is everyone safe? Tell me what happened, and your policy or car number."

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]

    def summary(self) -> dict:
        b = self.books
        return {"call_id": self.id, "policy_no": self.policy_no, "details": self.details, "claims": b["claims"],
                "tows": b["tows"], "callbacks": b["callbacks"], "safety": b["safety"], "turns": len(self.turns)}
