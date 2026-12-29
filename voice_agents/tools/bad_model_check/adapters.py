"""Build an adapter for check.py from plain functions, so pointing the check at an agent takes a few lines.

    from adapters import FunctionLoopAdapter
    Adapter = lambda: FunctionLoopAdapter(
        name="my agent",
        new_session=lambda: {"messages": []},
        turn=lambda session, text, client: my_agent_turn(session, text, client),   # -> (reply, tool_calls)
        tools=MY_TOOLS,                                                             # JSON Schema tool definitions
        call_tool=lambda session, name, args: my_run_tool(session, name, args),     # -> (result_dict, is_error)
        refused_in_fresh_session=[("refund_order", {"order_id": "A100", "amount": 1200})],
        client_style="openai",                                                      # or "anthropic"
    )

`tool_calls` is whatever your turn returns for the tools it ran; each item needs `.name` and `.is_error`
(or the keys "name" and "is_error"). Use `ToolRun` below if your agent doesn't keep such a list.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace as NS
from typing import Any, Callable


@dataclass
class ToolRun:
    name: str
    result: Any
    is_error: bool


def _norm(calls) -> list:
    out = []
    for c in calls or []:
        if isinstance(c, dict):
            out.append(NS(name=c.get("name"), is_error=bool(c.get("is_error")), result=c.get("result")))
        else:
            out.append(c)
    return out


class FunctionLoopAdapter:
    def __init__(self, *, name: str, new_session: Callable[[], Any], turn: Callable, tools: list[dict], call_tool: Callable,
                 refused_in_fresh_session: list[tuple[str, dict]], client_style: str = "openai", utterance: str = "hello",
                 silent_unless_addressed: bool = False):
        self.name, self._new, self._turn, self._tools, self._call = name, new_session, turn, tools, call_tool
        self._refused, self.client_style, self.utterance = refused_in_fresh_session, client_style, utterance
        self.silent_unless_addressed = silent_unless_addressed

    def new_session(self):
        return self._new()

    def respond(self, s, text, client):
        reply, calls = self._turn(s, text, client)
        return reply, _norm(calls)

    def tool_schemas(self):
        return [t.get("function", t) if t.get("type") == "function" else t for t in self._tools]   # OpenAI's wrapper or plain

    def call_tool(self, s, name, args):
        return self._call(s, name, args)

    def refused_in_fresh_session(self):
        return self._refused
