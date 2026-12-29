"""One discovery interview: consent, the guide's questions in order, at most one approved probe each, coded findings."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from .data import study_state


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
class InterviewCall:
    participant_id: str = "P1"
    st: dict = field(default_factory=study_state)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    ended: bool = False
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    @property
    def participant(self) -> dict:
        return self.st["participants"][self.participant_id]

    def greeting(self) -> str:
        return f"Hi, this is the {self.st['company']} research line. Am I speaking with {self.participant['first']}?"

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]
