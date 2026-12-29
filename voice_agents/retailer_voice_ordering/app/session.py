"""One ordering call from a shop. The caller is identified by caller ID (phone on file)."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from .data import CATALOG, Books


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
class OrderCall:
    retailer_id: str = "R-101"
    books: Books = field(default_factory=Books)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    cart: dict[str, int] = field(default_factory=dict)
    placed: dict | None = None
    callbacks: list[dict] = field(default_factory=list)
    ended: bool = False
    turns: list[Turn] = field(default_factory=list)
    memory: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    @property
    def retailer(self) -> dict:
        return self.books.retailers[self.retailer_id]

    def greeting(self) -> str:
        r = self.retailer
        return (f"Namaste {r['owner']}ji, {CATALOG['distributor']} order line. This call is recorded. "
                "What would you like to order today?")

    def all_tool_calls(self) -> list[ToolCall]:
        return [tc for t in self.turns for tc in t.tool_calls]

    def summary(self) -> dict:
        lat = [t.latency_ms for t in self.turns]
        return {"call_id": self.id, "retailer_id": self.retailer_id, "shop": self.retailer["shop"],
                "order": self.placed, "callbacks": self.callbacks, "open_cart": dict(self.cart), "turns": len(self.turns),
                "tool_calls": len(self.all_tool_calls()),
                "avg_turn_latency_ms": round(sum(lat) / len(lat), 1) if lat else 0.0}
