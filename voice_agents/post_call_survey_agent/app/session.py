"""One outbound survey call."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .data import COMPANY, NOW, contacts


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
class SurveyCall:
    job_id: str = "J-5101"
    now: datetime = NOW
    book: dict = field(default_factory=contacts)        # the CRM: contacts, suppression list, tickets
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    answers: dict = field(default_factory=dict)          # csat, resolved, nps, verbatim, codes
    tickets: list[dict] = field(default_factory=list)
    retry_at: str | None = None
    opted_out: bool = False
    status: str | None = None                            # completed | partial | refused | wrong_person | retry | opted_out
    ended: bool = False
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    @property
    def contact(self) -> dict:
        return self.book[self.job_id]

    def greeting(self) -> str:
        # No job details until we know we're talking to the right person.
        return f"Hello, this is the automated feedback line from {COMPANY}, and this call is recorded. Am I speaking with {self.contact['first']}?"

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]

    def summary(self) -> dict:
        lat = [t.latency_ms for t in self.turns]
        nps = self.answers.get("nps")
        segment = None if nps is None else "promoter" if nps >= 9 else "passive" if nps >= 7 else "detractor"
        return {"call_id": self.id, "job_id": self.job_id, "status": self.status, "answers": self.answers,
                "nps_segment": segment, "tickets": self.tickets, "retry_at": self.retry_at, "opted_out": self.opted_out,
                "turns": len(self.turns), "tool_calls": len(self.all_tool_calls()),
                "avg_turn_latency_ms": round(sum(lat) / len(lat), 1) if lat else 0.0}
