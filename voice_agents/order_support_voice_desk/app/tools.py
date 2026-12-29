"""Tools the voice agent can call, plus the policy checks that guard them.

Design choice worth calling out: every business rule (verify before disclosing,
explicit confirmation before a return, refund cap, lockout after failed checks)
is enforced *here, in code*. The prompt asks the model to follow the same rules,
but the agent cannot talk its way past them. That is what makes the agent safe
to put in front of real customers.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Callable

from .data import AUTO_REFUND_LIMIT_INR, DEMO_TODAY, NON_RETURNABLE_CATEGORIES, RETURN_WINDOW_DAYS
from .normalize import canonical_order_id

MAX_VERIFY_ATTEMPTS = 3

TICKET_CATEGORIES = ["delivery_delay", "damaged_item", "wrong_item", "missing_item", "payment_issue", "other"]
PRIORITIES = ["low", "normal", "high"]


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOL_SCHEMAS: list[dict] = [
    {
        "name": "verify_customer",
        "description": (
            "Verify the caller owns an order by matching the last four digits of the phone number on the account. "
            "Must succeed before any order details are shared. Ask the caller for the order number and the last "
            "four digits of their phone number first."
        ),
        "input_schema": _obj(
            {
                "order_id": {"type": "string", "description": "Order number as spoken, e.g. 'OD48213' or '48213'."},
                "phone_last4": {"type": "string", "description": "Last four digits of the caller's phone number."},
            },
            ["order_id", "phone_last4"],
        ),
    },
    {
        "name": "get_order_status",
        "description": "Get delivery status, ETA and items for a verified order.",
        "input_schema": _obj({"order_id": {"type": "string"}}, ["order_id"]),
    },
    {
        "name": "check_return_eligibility",
        "description": (
            "Check whether one item in a verified order can be returned, and the refund amount. "
            "Call this before offering a return."
        ),
        "input_schema": _obj(
            {"order_id": {"type": "string"}, "sku": {"type": "string", "description": "Item SKU from get_order_status."}},
            ["order_id", "sku"],
        ),
    },
    {
        "name": "create_return_request",
        "description": (
            "Create a return and refund request for one item. Only call after you have read the refund amount to "
            "the caller and they said yes; set customer_confirmed to true only in that case."
        ),
        "input_schema": _obj(
            {
                "order_id": {"type": "string"},
                "sku": {"type": "string"},
                "reason": {"type": "string", "description": "Short reason in the caller's words."},
                "customer_confirmed": {"type": "boolean"},
            },
            ["order_id", "sku", "reason", "customer_confirmed"],
        ),
    },
    {
        "name": "raise_support_ticket",
        "description": "Open a ticket for an issue the agent cannot fix on the call (delay, damage, wrong or missing item, payment).",
        "input_schema": _obj(
            {
                "order_id": {"type": "string", "description": "Order number, or 'none' if not order related."},
                "category": {"type": "string", "enum": TICKET_CATEGORIES},
                "priority": {"type": "string", "enum": PRIORITIES},
                "summary": {"type": "string", "description": "One or two sentences for the back-office team."},
            },
            ["order_id", "category", "priority", "summary"],
        ),
    },
    {
        "name": "transfer_to_human",
        "description": "Hand the call to a human agent. Use when the caller asks for a person, is upset, or the request is out of policy.",
        "input_schema": _obj({"reason": {"type": "string"}}, ["reason"]),
    },
]


class ToolError(Exception):
    pass


def _require_verified(session, order_id: str) -> dict:
    oid = canonical_order_id(order_id)
    if session.locked:
        raise ToolError("Verification is locked after too many failed attempts. Transfer to a human agent.")
    if oid not in session.verified_orders:
        raise ToolError(f"Order {oid} is not verified on this call. Call verify_customer first.")
    order = session.store.orders.get(oid)
    if order is None:
        raise ToolError(f"Order {oid} not found.")
    return order


def verify_customer(session, order_id: str, phone_last4: str) -> dict:
    oid = canonical_order_id(order_id)
    digits = "".join(ch for ch in phone_last4 if ch.isdigit())
    if session.locked:
        return {"verified": False, "locked": True, "message": "Too many failed attempts. Offer a transfer to a human agent."}
    order = session.store.orders.get(oid)
    customer = session.store.customers.get(order["customer_id"]) if order else None
    phone_digits = "".join(ch for ch in customer["phone"] if ch.isdigit()) if customer else ""
    if order and len(digits) == 4 and phone_digits.endswith(digits):
        session.verified_orders.add(oid)
        session.customer_first_name = customer["first_name"]
        return {"verified": True, "order_id": oid, "customer_first_name": customer["first_name"]}
    session.failed_verifications += 1
    left = MAX_VERIFY_ATTEMPTS - session.failed_verifications
    if left <= 0:
        session.locked = True
        return {"verified": False, "locked": True, "message": "Too many failed attempts. Offer a transfer to a human agent."}
    # Never reveal which half was wrong: that would help someone guess.
    return {"verified": False, "attempts_left": left, "message": "Order number and phone digits did not match."}


def get_order_status(session, order_id: str) -> dict:
    order = _require_verified(session, order_id)
    out: dict[str, Any] = {
        "order_id": canonical_order_id(order_id),
        "status": order["status"],
        "courier": order["courier"],
        "items": [{"sku": i["sku"], "name": i["name"], "qty": i["qty"], "price_inr": i["price_inr"]} for i in order["items"]],
    }
    for key in ("eta", "delivered_on", "last_scan"):
        if key in order:
            out[key] = order[key]
    return out


def check_return_eligibility(session, order_id: str, sku: str) -> dict:
    order = _require_verified(session, order_id)
    item = next((i for i in order["items"] if i["sku"].lower() == sku.lower()), None)
    if item is None:
        raise ToolError(f"SKU {sku} is not in this order. Items: {[i['sku'] for i in order['items']]}")
    if order["status"] != "delivered":
        return {"eligible": False, "reason": "It hasn't been delivered yet.", "hint": "Offer a delivery ticket instead."}
    if item["category"] in NON_RETURNABLE_CATEGORIES:
        return {"eligible": False, "reason": "It's in a non-returnable category for hygiene reasons."}
    delivered = date.fromisoformat(order["delivered_on"])
    window_ends = delivered + timedelta(days=RETURN_WINDOW_DAYS)
    if DEMO_TODAY > window_ends:
        return {"eligible": False, "reason": f"The {RETURN_WINDOW_DAYS}-day return window ended on {window_ends.isoformat()}.", "window_ended": window_ends.isoformat()}
    refund = item["price_inr"] * item["qty"]
    return {
        "eligible": True,
        "item": item["name"],
        "refund_inr": refund,
        "window_ends": window_ends.isoformat(),
        "needs_human_review": refund > AUTO_REFUND_LIMIT_INR,
        "refund_to": "original payment method",
    }


def create_return_request(session, order_id: str, sku: str, reason: str, customer_confirmed: bool) -> dict:
    if not customer_confirmed:
        raise ToolError("Caller has not confirmed. Read the refund amount and ask for a clear yes first.")
    elig = check_return_eligibility(session, order_id, sku)
    if not elig["eligible"]:
        raise ToolError(f"Not eligible: {elig['reason']}")
    rma = session.store.next_return_id()
    status = "pending_review" if elig["needs_human_review"] else "approved"
    record = {
        "return_id": rma,
        "order_id": canonical_order_id(order_id),
        "sku": sku,
        "reason": reason,
        "refund_inr": elig["refund_inr"],
        "status": status,
        "pickup_date": (DEMO_TODAY + timedelta(days=2)).isoformat() if status == "approved" else None,
    }
    session.store.returns.append(record)
    note = (
        "A specialist reviews refunds above the auto-approval limit within 24 hours."
        if status == "pending_review"
        else "Refund is issued once the courier picks the item up."
    )
    return {**record, "note": note}


def raise_support_ticket(session, order_id: str, category: str, priority: str, summary: str) -> dict:
    if category not in TICKET_CATEGORIES:
        raise ToolError(f"Unknown category {category}")
    oid = canonical_order_id(order_id) if order_id.lower() != "none" else None
    if oid and oid not in session.verified_orders:
        raise ToolError("Verify the caller before raising a ticket against an order.")
    tid = session.store.next_ticket_id()
    sla_hours = {"high": 4, "normal": 24, "low": 72}[priority]
    rec = {"ticket_id": tid, "order_id": oid, "category": category, "priority": priority, "summary": summary, "sla_hours": sla_hours}
    session.store.tickets.append(rec)
    return rec


def transfer_to_human(session, reason: str) -> dict:
    session.handoff_reason = reason
    return {"transferred": True, "queue": "tier2_support", "estimated_wait_minutes": 3, "context_passed": True}


REGISTRY: dict[str, Callable[..., dict]] = {
    "verify_customer": verify_customer,
    "get_order_status": get_order_status,
    "check_return_eligibility": check_return_eligibility,
    "create_return_request": create_return_request,
    "raise_support_ticket": raise_support_ticket,
    "transfer_to_human": transfer_to_human,
}


def run_tool(session, name: str, args: dict) -> tuple[dict, bool]:
    """Run a tool and return (result, is_error). Errors go back to the model as text it can recover from."""
    fn = REGISTRY.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}"}, True
    try:
        return fn(session, **args), False
    except ToolError as e:
        return {"error": str(e)}, True
    except TypeError as e:  # wrong/missing arguments
        return {"error": f"Bad arguments: {e}"}, True


# Every call from a model goes through this: arguments are checked against the schema first, and a tool that fails
# on odd input returns an error to the model instead of ending the call.
from .guard import check_args as _check_args  # noqa: E402

_run_tool_unchecked = run_tool


def run_tool(s, name: str, args: dict) -> tuple[dict, bool]:  # noqa: F811
    bad = _check_args(TOOL_SCHEMAS, name, args)
    if bad:
        return {"error": bad}, True
    try:
        return _run_tool_unchecked(s, name, args)
    except Exception as e:  # noqa: BLE001
        return {"error": f"The tool couldn't use those arguments ({type(e).__name__}). Check them and try again."}, True
