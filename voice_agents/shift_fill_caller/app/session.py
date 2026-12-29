"""One fill campaign: the agent calls staff one after another until the open shift is taken or nobody is left."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .data import NOW, fill_state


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
    staff: str | None = None


@dataclass
class FillCampaign:
    now: datetime = NOW
    st: dict = field(default_factory=fill_state)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    ended: bool = False
    current: str | None = None          # staff id on the line, or None between calls
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]

    def summary(self) -> dict:
        st = self.st
        return {"shift": st["shift"], "booked": st["booked"], "calls": st["calls"], "opt_outs": st["opt_outs"], "callbacks": st["callbacks"]}
