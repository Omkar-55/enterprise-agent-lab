"""One screening call."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from .data import COMPANY, ROLES, candidates, slots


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
class ScreenCall:
    candidate_id: str = "C-301"
    book: dict = field(default_factory=candidates)
    open_slots: list = field(default_factory=slots)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    role: str | None = None
    answers: dict = field(default_factory=dict)          # question id -> parsed value
    notes: list[str] = field(default_factory=list)       # candidate's words, protected details removed
    asked: list[str] = field(default_factory=list)       # question ids in the order asked (same for everyone)
    knockout: dict | None = None
    protected_removed: list[str] = field(default_factory=list)
    blocked_agent_lines: list[dict] = field(default_factory=list)
    interview: dict | None = None
    human_requested: bool = False
    status: str | None = None
    ended: bool = False
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    def __post_init__(self):
        self.role = self.role or self.candidate["role"]

    @property
    def candidate(self) -> dict:
        return self.book[self.candidate_id]

    def greeting(self) -> str:
        r = ROLES[self.candidate["role"]]
        return (f"Hello, this is the automated hiring assistant for {COMPANY}, calling about a {r['title']} application. "
                f"The call is recorded and a recruiter makes every decision. Am I speaking with {self.candidate['first']}?")

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]

    def scorecard(self) -> dict:
        from .tools import score
        return score(self)

    def summary(self) -> dict:
        lat = [t.latency_ms for t in self.turns]
        return {"call_id": self.id, "candidate_id": self.candidate_id, "role": self.role, "status": self.status,
                "scorecard": self.scorecard(), "notes": self.notes, "asked": self.asked, "knockout": self.knockout,
                "interview": self.interview, "human_requested": self.human_requested,
                "protected_details_removed": self.protected_removed, "blocked_agent_lines": len(self.blocked_agent_lines),
                "turns": len(self.turns), "avg_turn_latency_ms": round(sum(lat) / len(lat), 1) if lat else 0.0}
