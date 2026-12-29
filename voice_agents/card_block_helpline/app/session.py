"""One call to the card helpline. The caller ID is the starting point; blocking needs little, everything else needs more."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .data import BANK, NOW, bank_state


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
class CardCall:
    caller_id: str | None = "9811100001"
    now: datetime = NOW
    st: dict = field(default_factory=bank_state)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    customer: str | None = None          # registered mobile of the cardholder once identified
    verified: bool = False                # year of birth and registered pincode both matched
    ended: bool = False
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    def greeting(self) -> str:
        return f"{BANK} card helpline. If your card is lost or stolen, I can block it right away. What's happened?"

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]

    def summary(self) -> dict:
        st = self.st
        return {"call_id": self.id, "blocks": st["blocks"], "locks": st["locks"], "disputes": st["disputes"],
                "replacements": st["replacements"], "fraud_callbacks": st["fraud_callbacks"], "turns": len(self.turns)}
