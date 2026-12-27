"""Per-call state: what has been verified, what the agent did, and how long it took."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from .data import Store

GREETING = "Thanks for calling ShopSphere support, this call may be recorded. How can I help you today?"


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
class CallSession:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    store: Store = field(default_factory=Store)
    verified_orders: set[str] = field(default_factory=set)
    customer_first_name: str | None = None
    failed_verifications: int = 0
    locked: bool = False
    handoff_reason: str | None = None
    ended: bool = False
    started_at: float = field(default_factory=time.time)
    turns: list[Turn] = field(default_factory=list)
    # Brain-specific scratch space (LLM message history, mock state machine, ...)
    memory: dict[str, Any] = field(default_factory=dict)

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]

    def summary(self) -> dict:
        """Structured after-call record, the kind of thing you'd push into a CRM."""
        calls = self.all_tool_calls()
        names = [c.name for c in calls if not c.is_error]
        intents = []
        if "get_order_status" in names:
            intents.append("order_status")
        if "check_return_eligibility" in names or "create_return_request" in names:
            intents.append("return_refund")
        if "raise_support_ticket" in names:
            intents.append("issue_report")
        if self.handoff_reason:
            disposition = "transferred_to_human"
        elif self.store.returns or self.store.tickets or "get_order_status" in names:
            disposition = "resolved_by_agent"
        else:
            disposition = "no_action"
        lat = [t.latency_ms for t in self.turns]
        return {
            "call_id": self.id,
            "disposition": disposition,
            "intents": intents or ["unknown"],
            "verified": bool(self.verified_orders),
            "verification_failures": self.failed_verifications,
            "returns": self.store.returns,
            "tickets": self.store.tickets,
            "handoff_reason": self.handoff_reason,
            "turns": len(self.turns),
            "tool_calls": len(calls),
            "tool_errors": sum(1 for c in calls if c.is_error),
            "avg_turn_latency_ms": round(sum(lat) / len(lat), 1) if lat else 0.0,
            "p95_turn_latency_ms": round(sorted(lat)[max(0, int(len(lat) * 0.95) - 1)], 1) if lat else 0.0,
            "duration_s": round(time.time() - self.started_at, 1),
        }
