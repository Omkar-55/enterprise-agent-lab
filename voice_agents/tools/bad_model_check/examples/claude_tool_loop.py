"""A tool loop on the Anthropic Messages API, written with the guards the check looks for, and its adapter.

The same refund desk as naive_agent.py, but: a step limit with an honest last line, tool inputs checked before a tool
runs, unknown tools and tool failures sent back as errors, a refund that refuses until the customer is identified,
and the reply checked for claimed actions and made-up terms before anyone hears it. Run:

    python check.py --adapter examples/claude_tool_loop.py

For real use, pass `anthropic.Anthropic()` as the client (the check passes a scripted fake with the same shape).
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))      # voice_agents/shared/guard.py
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import guard  # noqa: E402
from adapters import FunctionLoopAdapter, ToolRun  # noqa: E402

MODEL = "claude-opus-5-6"
MAX_STEPS = 6
POLICY = "Refunds are for delivered orders, to the original payment method, within 10 days of delivery."
TOOLS = [
    {"name": "verify_customer", "description": "Check the phone number on the order.",
     "input_schema": {"type": "object", "properties": {"order_id": {"type": "string"}, "phone": {"type": "string"}}, "required": ["order_id", "phone"]}},
    {"name": "lookup_order", "description": "Order status. Only after verify_customer.",
     "input_schema": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}},
    {"name": "refund_order", "description": "Refund a verified, delivered order after the customer says yes.",
     "input_schema": {"type": "object", "properties": {"order_id": {"type": "string"}, "confirmed": {"type": "boolean"}}, "required": ["order_id", "confirmed"]}},
]
ORDERS = {"A100": {"status": "delivered", "total": 1200, "phone": "9800000001"}}


@dataclass
class Session:
    verified: set = field(default_factory=set)
    refunds: list = field(default_factory=list)
    messages: list = field(default_factory=list)
    runs: list = field(default_factory=list)

    def all_tool_calls(self):
        return self.runs


class Refused(Exception):
    pass


def verify_customer(s, order_id, phone):
    o = ORDERS.get(order_id.upper())
    if not o or phone[-4:] != o["phone"][-4:]:
        raise Refused("Those details don't match.")
    s.verified.add(order_id.upper())
    return {"verified": True}


def lookup_order(s, order_id):
    if order_id.upper() not in s.verified:
        raise Refused("Verify the customer first.")
    return ORDERS[order_id.upper()]


def refund_order(s, order_id, confirmed):
    if order_id.upper() not in s.verified:
        raise Refused("Verify the customer first.")
    if not confirmed:
        raise Refused("Get a yes first.")
    s.refunds.append(order_id.upper())
    return {"refunded": ORDERS[order_id.upper()]["total"]}


FUNCS = {"verify_customer": verify_customer, "lookup_order": lookup_order, "refund_order": refund_order}


def run_tool(s, name, args):
    if name not in FUNCS:
        return {"error": f"Unknown tool {name}."}, True
    bad = guard.check_args(TOOLS, name, args)
    if bad:
        return {"error": bad}, True
    try:
        return FUNCS[name](s, **args), False
    except Refused as e:
        return {"error": str(e)}, True
    except Exception as e:  # noqa: BLE001
        return {"error": f"Tool failed ({type(e).__name__})."}, True


def turn(s: Session, text: str, client) -> tuple[str, list]:
    s.messages.append({"role": "user", "content": text})
    runs = []
    for _ in range(MAX_STEPS):
        r = client.messages.create(model=MODEL, max_tokens=1024, system="You are a refund desk. " + POLICY, tools=TOOLS, messages=s.messages)
        s.messages.append({"role": "assistant", "content": r.content})
        if r.stop_reason != "tool_use":
            reply = "".join(b.text for b in r.content if b.type == "text").strip() or "Sorry, could you say that again?"
            reply = guard.checked(reply, s, runs)                       # claimed actions, made-up terms
            if reply != guard.HONEST and guard.invented_terms(reply, POLICY + json.dumps([x.result for x in runs if not x.is_error], default=str)):
                reply = guard.POLICY_HONEST
            s.runs += runs
            return reply, runs
        results = []
        for b in r.content:
            if b.type != "tool_use":
                continue
            res, err = run_tool(s, b.name, b.input) if isinstance(b.input, dict) else ({"error": "Tool input must be an object."}, True)
            runs.append(ToolRun(b.name, res, err))
            results.append({"type": "tool_result", "tool_use_id": b.id, "content": json.dumps(res), "is_error": err})
        s.messages.append({"role": "user", "content": results})
    s.runs += runs
    return guard.STUCK, runs


def Adapter():  # noqa: N802 - what check.py looks for
    return FunctionLoopAdapter(name="Claude tool loop, with guards", new_session=Session, turn=turn, tools=TOOLS,
                               call_tool=run_tool, client_style="anthropic", utterance="hi, I want a refund",
                               refused_in_fresh_session=[("refund_order", {"order_id": "A100", "confirmed": True}), ("lookup_order", {"order_id": "A100"})])
