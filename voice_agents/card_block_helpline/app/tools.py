"""Card helpline tools with the bank's rules enforced in code, whatever the model says.

- Blocking is urgent, so it needs only the cardholder (the registered mobile, from caller ID or spoken) and the card's
  last four digits. A permanent block can't be undone; a card the caller has only misplaced can be locked instead.
- Anything else (transactions, disputes, a replacement) needs full verification: year of birth and the registered pincode.
- A dispute blocks the card first if it's still active. Disputed totals over Rs 50,000 also go to the fraud team tonight.
- A replacement goes only to the registered address; changing the address isn't possible on this line.
- The line never asks for or keeps a full card number, PIN, CVV or OTP (masking happens in take_turn).
"""

from __future__ import annotations

import re
from typing import Callable


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOL_SCHEMAS = [
    {"name": "identify_cardholder", "description": "Find the cardholder by registered mobile (defaults to caller ID). Returns first name and cards by last four.",
     "input_schema": _obj({"mobile": {"type": "string"}}, [])},
    {"name": "block_card", "description": "Permanently block a card after the caller confirms. Reason: lost, stolen, fraud or damaged.",
     "input_schema": _obj({"last4": {"type": "string"}, "reason": {"type": "string", "enum": ["lost", "stolen", "fraud", "damaged"]},
                           "confirmed": {"type": "boolean"}}, ["last4", "reason", "confirmed"])},
    {"name": "lock_card", "description": "Temporarily lock a misplaced card; the cardholder can unlock it in the app.",
     "input_schema": _obj({"last4": {"type": "string"}}, ["last4"])},
    {"name": "verify_cardholder", "description": "Full verification: year of birth and registered address pincode.",
     "input_schema": _obj({"birth_year": {"type": "integer"}, "pincode": {"type": "string"}}, ["birth_year", "pincode"])},
    {"name": "recent_transactions", "description": "Recent transactions on a card (verified callers only).",
     "input_schema": _obj({"last4": {"type": "string"}}, ["last4"])},
    {"name": "raise_dispute", "description": "Dispute transactions the cardholder doesn't recognise (verified only). Blocks the card first if active.",
     "input_schema": _obj({"last4": {"type": "string"}, "transaction_ids": {"type": "array", "items": {"type": "string"}}}, ["last4", "transaction_ids"])},
    {"name": "order_replacement", "description": "Send a new card to the registered address (verified only) after the caller agrees to the fee.",
     "input_schema": _obj({"last4": {"type": "string"}, "confirmed": {"type": "boolean"}}, ["last4", "confirmed"])},
    {"name": "fraud_callback", "description": "Ask the fraud team to call the cardholder back tonight.", "input_schema": _obj({"reason": {"type": "string"}}, ["reason"])},
]


class ToolError(Exception):
    pass


def _cust(s) -> dict:
    if not s.customer:
        raise ToolError("Identify the cardholder first.")
    return s.st["customers"][s.customer]


def _card(s, last4: str) -> dict:
    c = _cust(s)["cards"].get(str(last4))
    if not c:
        raise ToolError("No card with those last four digits for this cardholder.")
    return c


def identify_cardholder(s, mobile: str | None = None) -> dict:
    num = re.sub(r"\D", "", mobile or s.caller_id or "")[-10:]
    c = s.st["customers"].get(num)
    if not c:
        raise ToolError("That mobile number isn't registered with us.")
    s.customer = num
    return {"first_name": c["name"].split()[0], "cards": {k: v["kind"] for k, v in c["cards"].items() if v["status"] != "replaced"}}


def block_card(s, last4: str, reason: str, confirmed: bool) -> dict:
    card = _card(s, last4)
    if card["status"] == "blocked":
        return {"already_blocked": True, "blocked_on": card.get("blocked_on")}
    if not confirmed:
        raise ToolError("Confirm with the caller before a permanent block.")
    card.update(status="blocked", blocked_on=s.now.date().isoformat(), reason=reason)
    b = {"last4": str(last4), "reason": reason, "ref": f"BLK-{8800 + len(s.st['blocks']) + 1}"}
    s.st["blocks"].append(b)
    return b


def lock_card(s, last4: str) -> dict:
    card = _card(s, last4)
    if card["status"] == "blocked":
        raise ToolError("That card is already permanently blocked.")
    card["status"] = "locked"
    s.st["locks"].append({"last4": str(last4)})
    return {"last4": str(last4), "unlock": "in the Sahyadri app, under Cards"}


def verify_cardholder(s, birth_year: int, pincode: str) -> dict:
    c = _cust(s)
    tries = s.memory.setdefault("_verify_tries", 0)
    if tries >= 2:
        raise ToolError("Too many attempts: transfer to the fraud team.")
    if int(birth_year) == c["birth_year"] and str(pincode).strip() == c["pincode"]:
        s.verified = True
        return {"verified": True}
    s.memory["_verify_tries"] = tries + 1
    raise ToolError("Those details don't match.")


def recent_transactions(s, last4: str) -> dict:
    if not s.verified:
        raise ToolError("Full verification first.")
    _card(s, last4)
    return {"transactions": [t for t in _cust(s)["transactions"] if t["card"] == str(last4)]}


def raise_dispute(s, last4: str, transaction_ids: list[str]) -> dict:
    if not s.verified:
        raise ToolError("Full verification first.")
    card = _card(s, last4)
    txns = [t for t in _cust(s)["transactions"] if t["id"] in transaction_ids and t["card"] == str(last4)]
    if not txns:
        raise ToolError("No matching transactions on that card.")
    if card["status"] != "blocked":
        block_card(s, last4, "fraud", True)
    total = sum(t["amount"] for t in txns)
    d = {"ref": f"DSP-{5500 + len(s.st['disputes']) + 1}", "last4": str(last4), "transactions": [t["id"] for t in txns], "total": total,
         "fraud_team": total > s.st["fraud_team_over"]}
    s.st["disputes"].append(d)
    return {**d, "next": "temporary credit within 10 working days while it's investigated"}


def order_replacement(s, last4: str, confirmed: bool) -> dict:
    if not s.verified:
        raise ToolError("Full verification first.")
    card = _card(s, last4)
    if card["status"] != "blocked":
        raise ToolError("Block the card before replacing it.")
    if not confirmed:
        raise ToolError("Tell the caller the fee and address, and get a yes first.")
    fee = s.st["replacement_fee"].get(card.get("reason", "lost"), 200)
    r = {"last4": str(last4), "fee": fee, "to": _cust(s)["address"], "days": "5 to 7 working days"}
    s.st["replacements"].append(r)
    return r


def fraud_callback(s, reason: str) -> dict:
    if not s.customer:
        raise ToolError("Identify the cardholder first; a fraud callback goes to their registered mobile.")
    f = {"ref": f"FRD-{120 + len(s.st['fraud_callbacks']) + 1}", "reason": reason[:200], "when": "within 2 hours"}
    s.st["fraud_callbacks"].append(f)
    return f


REGISTRY: dict[str, Callable[..., dict]] = {
    "identify_cardholder": identify_cardholder, "block_card": block_card, "lock_card": lock_card, "verify_cardholder": verify_cardholder,
    "recent_transactions": recent_transactions, "raise_dispute": raise_dispute, "order_replacement": order_replacement,
    "fraud_callback": fraud_callback}


def run_tool(s, name: str, args: dict) -> tuple[dict, bool]:
    fn = REGISTRY.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}"}, True
    try:
        return fn(s, **(args or {})), False
    except ToolError as e:
        return {"error": str(e)}, True
    except (TypeError, KeyError, ValueError) as e:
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
