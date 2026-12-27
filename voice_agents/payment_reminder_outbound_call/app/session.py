"""One outbound call: who we called, whether we reached the right person, what was agreed."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from datetime import datetime

from .data import AGENT_NAME, DEMO_NOW, LENDER, Ledger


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
    account_id: str = "ACC-201"
    ledger: Ledger = field(default_factory=Ledger)
    now: datetime = DEMO_NOW  # simulated wall-clock time of the call
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    rpc_verified: bool = False
    rpc_failures: int = 0
    ended: bool = False
    started_at: float = field(default_factory=time.time)
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)

    @property
    def account(self) -> dict:
        return self.ledger.accounts[self.account_id]

    def opening_line(self) -> str:
        # Disclose up front: automated, who is calling, recorded. Name only, nothing about money.
        return (f"Hello, this is {AGENT_NAME}, an automated assistant calling from {LENDER}. This call is recorded. "
                f"Am I speaking with {self.account['name']}?")

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]

    def outcome(self) -> str:
        L = self.ledger
        mine = lambda seq: [r for r in seq if r.get("account_id") == self.account_id]  # noqa: E731
        if mine(L.opt_outs):
            return "opted_out"
        if mine(L.hardship_cases):
            return "hardship_referred"
        if mine(L.disputes):
            return "dispute_raised"
        if mine(L.promises):
            return "promise_to_pay"
        if mine(L.links_sent):
            return "payment_link_sent"
        if mine(L.callbacks):
            return "callback_booked"
        if not self.rpc_verified:
            return "right_party_not_reached"
        return "reminded_no_commitment"

    def summary(self) -> dict:
        L = self.ledger
        mine = lambda seq: [r for r in seq if r.get("account_id") == self.account_id]  # noqa: E731
        calls = self.all_tool_calls()
        lat = [t.latency_ms for t in self.turns]
        return {
            "call_id": self.id, "account_id": self.account_id, "outcome": self.outcome(),
            "right_party_contact": self.rpc_verified,
            "debt_disclosed": any(c.name == "get_account_summary" and not c.is_error for c in calls),
            "promises": mine(L.promises), "payment_links": mine(L.links_sent), "disputes": mine(L.disputes),
            "hardship": mine(L.hardship_cases), "callbacks": mine(L.callbacks), "opted_out": bool(mine(L.opt_outs)),
            "turns": len(self.turns), "tool_calls": len(calls), "tool_errors": sum(c.is_error for c in calls),
            "avg_turn_latency_ms": round(sum(lat) / len(lat), 1) if lat else 0.0,
        }
