"""Per-shift state for one worker's headset, and the end-of-shift log."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from .data import Warehouse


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
class ShiftSession:
    worker_id: str = "W17"
    language: str = "en-IN"
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    wh: Warehouse = field(default_factory=Warehouse)
    current_task: str | None = None
    ended: bool = False
    started_at: float = field(default_factory=time.time)
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]

    def summary(self) -> dict:
        calls = self.all_tool_calls()
        lat = [t.latency_ms for t in self.turns]
        picks = [t for t in self.wh.picks.get(self.worker_id, []) if t.get("done")]
        return {
            "session_id": self.id,
            "worker_id": self.worker_id,
            "picks_confirmed": [{"task_id": t["task_id"], "picked_qty": t["picked_qty"], "asked_qty": t["qty"]} for t in picks],
            "exceptions": self.wh.exceptions,
            "incidents": self.wh.incidents,
            "count_adjustments": self.wh.adjustments,
            "supervisor_pages": self.wh.pages,
            "utterances": len(self.turns),
            "tool_calls": len(calls),
            "tool_errors": sum(1 for c in calls if c.is_error),
            "avg_turn_latency_ms": round(sum(lat) / len(lat), 1) if lat else 0.0,
            "duration_s": round(time.time() - self.started_at, 1),
        }


def greeting(worker_name: str) -> str:
    return f"Hi {worker_name}, floor assistant ready. Ask for your next pick, check stock, log a count or report an incident."
