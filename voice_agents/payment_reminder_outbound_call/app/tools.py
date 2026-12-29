"""Tools for the reminder agent, with collections rules enforced in code.

- Nothing about the debt is said until the right person is confirmed (name + birth year).
  Telling a family member or colleague about someone's debt is a serious breach.
- The agent never takes card or bank details on the call; it sends a secure link by SMS
  to the number already on file.
- Promise-to-pay dates and amounts have limits; anything outside goes to a specialist.
- Callbacks can only be booked inside the customer's local calling hours.
- "Stop calling" is honoured immediately and permanently for this channel.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Callable
from zoneinfo import ZoneInfo

from .data import CALL_WINDOW, MAX_PROMISE_DAYS


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOL_SCHEMAS: list[dict] = [
    {"name": "verify_identity",
     "description": "Confirm you are speaking to the account holder. Ask them to confirm their full name and their year of birth. Required before saying anything about the account.",
     "input_schema": _obj({"name_confirmed": {"type": "boolean", "description": "True only if the person said they are the named account holder."},
                           "birth_year": {"type": "string"}}, ["name_confirmed", "birth_year"])},
    {"name": "get_account_summary", "description": "Total due, minimum due, due date and days overdue. Only after verify_identity succeeds.",
     "input_schema": _obj({}, [])},
    {"name": "check_recent_payments", "description": "Payments received or processing in the last 7 days. Use when the customer says they already paid.",
     "input_schema": _obj({}, [])},
    {"name": "send_payment_link",
     "description": "Send a secure payment link by SMS to the phone number on file. Never ask for card or bank details on the call.",
     "input_schema": _obj({"amount_inr": {"type": "integer"}}, ["amount_inr"])},
    {"name": "record_promise_to_pay",
     "description": f"Record the customer's commitment to pay an amount on a date (YYYY-MM-DD). Date must be within {MAX_PROMISE_DAYS} days and amount at least the minimum due.",
     "input_schema": _obj({"amount_inr": {"type": "integer"}, "pay_date": {"type": "string"}}, ["amount_inr", "pay_date"])},
    {"name": "raise_dispute", "description": "Log a dispute about the amount or a transaction. Reminders pause until it is resolved.",
     "input_schema": _obj({"reason": {"type": "string"}}, ["reason"])},
    {"name": "flag_hardship",
     "description": "Customer reports financial hardship (job loss, medical emergency, etc). Routes to a specialist and pauses reminders. Don't pressure them for payment after this.",
     "input_schema": _obj({"reason": {"type": "string"}}, ["reason"])},
    {"name": "schedule_callback",
     "description": "Book a callback at a local date-time the customer chose (ISO 8601, e.g. 2026-12-30T17:00). Must fall within calling hours.",
     "input_schema": _obj({"local_datetime": {"type": "string"}}, ["local_datetime"])},
    {"name": "record_opt_out", "description": "Customer asked not to receive reminder calls. Honour it immediately, then end the call politely.",
     "input_schema": _obj({}, [])},
]


class ToolError(Exception):
    pass


def _acct(s) -> dict:
    return s.ledger.accounts[s.account_id]


def _require_rpc(s):
    if not s.rpc_verified:
        raise ToolError("Identity not verified. Do not discuss the account; verify the account holder first.")


def verify_identity(s, name_confirmed: bool, birth_year: str) -> dict:
    a = _acct(s)
    if s.rpc_failures >= 2:
        return {"verified": False, "locked": True, "message": "Too many failed checks. End the call without discussing the account."}
    digits = "".join(ch for ch in str(birth_year) if ch.isdigit())
    if name_confirmed and digits == str(a["birth_year"]):
        s.rpc_verified = True
        return {"verified": True, "first_name": a["name"].split()[0]}
    s.rpc_failures += 1
    return {"verified": False, "attempts_left": max(0, 2 - s.rpc_failures),
            "message": "Could not confirm. Don't reveal anything about the account."}


def get_account_summary(s) -> dict:
    _require_rpc(s)
    a = _acct(s)
    dpd = (s.now.date() - date.fromisoformat(a["due_date"])).days
    return {"total_due_inr": a["total_due"], "min_due_inr": a["min_due"], "due_date": a["due_date"],
            "days_overdue": max(0, dpd), "late_fee_note": "A late fee may apply on the next statement if the minimum isn't paid."}


def check_recent_payments(s) -> dict:
    _require_rpc(s)
    recent = [p for p in _acct(s)["payments"] if (s.now.date() - date.fromisoformat(p["date"])).days <= 7]
    return {"payments": recent}


def send_payment_link(s, amount_inr: int) -> dict:
    _require_rpc(s)
    a = _acct(s)
    if amount_inr <= 0 or amount_inr > a["total_due"]:
        raise ToolError(f"Amount must be between 1 and {a['total_due']}.")
    rec = {"link_id": s.ledger.next_id("PAY", s.ledger.links_sent, 5000), "account_id": s.account_id,
           "amount_inr": amount_inr, "sent_to": "number on file ending " + a["phone"][-4:], "expires_in_hours": 24}
    s.ledger.links_sent.append(rec)
    return rec


def record_promise_to_pay(s, amount_inr: int, pay_date: str) -> dict:
    _require_rpc(s)
    a = _acct(s)
    try:
        d = date.fromisoformat(pay_date[:10])
    except ValueError as e:
        raise ToolError("pay_date must be YYYY-MM-DD") from e
    today = s.now.date()
    if d < today:
        raise ToolError("Date is in the past.")
    if (d - today).days > MAX_PROMISE_DAYS:
        raise ToolError(f"Dates more than {MAX_PROMISE_DAYS} days out need a specialist. Offer a specialist callback or flag hardship if relevant.")
    if amount_inr < a["min_due"]:
        raise ToolError(f"Amount below the minimum due ({a['min_due']}). Offer a specialist callback for a payment plan.")
    rec = {"promise_id": s.ledger.next_id("PTP", s.ledger.promises, 700), "account_id": s.account_id,
           "amount_inr": min(amount_inr, a["total_due"]), "pay_date": d.isoformat(), "reminder": "SMS on the morning of the date"}
    s.ledger.promises.append(rec)
    return rec


def raise_dispute(s, reason: str) -> dict:
    _require_rpc(s)
    rec = {"dispute_id": s.ledger.next_id("DSP", s.ledger.disputes, 300), "account_id": s.account_id, "reason": reason,
           "reminders_paused": True, "sla_days": 7}
    s.ledger.disputes.append(rec)
    return rec


def flag_hardship(s, reason: str) -> dict:
    _require_rpc(s)
    rec = {"case_id": s.ledger.next_id("HRD", s.ledger.hardship_cases, 120), "account_id": s.account_id, "reason": reason,
           "reminders_paused_days": 14, "specialist_callback": "within 2 working days"}
    s.ledger.hardship_cases.append(rec)
    return rec


def schedule_callback(s, local_datetime: str) -> dict:
    a = _acct(s)
    try:
        dt = datetime.fromisoformat(local_datetime)
    except ValueError as e:
        raise ToolError("local_datetime must be ISO 8601, e.g. 2026-12-30T17:00") from e
    tz = ZoneInfo(a["tz"])
    dt = dt.replace(tzinfo=tz) if dt.tzinfo is None else dt.astimezone(tz)
    if dt <= s.now:
        raise ToolError("Callback time must be in the future.")
    if not (CALL_WINDOW[0] <= dt.hour < CALL_WINDOW[1]):
        raise ToolError(f"Callbacks must be between {CALL_WINDOW[0]}:00 and {CALL_WINDOW[1]}:00 the customer's local time. Offer another time.")
    rec = {"callback_id": s.ledger.next_id("CB", s.ledger.callbacks, 80), "account_id": s.account_id,
           "local_datetime": dt.isoformat(timespec="minutes"), "discloses_nothing": not s.rpc_verified}
    s.ledger.callbacks.append(rec)
    return rec


def record_opt_out(s) -> dict:
    a = _acct(s)
    a["opted_out"] = True
    rec = {"account_id": s.account_id, "channel": "automated_voice", "effective": "immediately"}
    s.ledger.opt_outs.append(rec)
    s.ended = True
    return rec


REGISTRY: dict[str, Callable[..., dict]] = {
    "verify_identity": verify_identity, "get_account_summary": get_account_summary,
    "check_recent_payments": check_recent_payments, "send_payment_link": send_payment_link,
    "record_promise_to_pay": record_promise_to_pay, "raise_dispute": raise_dispute,
    "flag_hardship": flag_hardship, "schedule_callback": schedule_callback, "record_opt_out": record_opt_out,
}


def run_tool(s, name: str, args: dict) -> tuple[dict, bool]:
    fn = REGISTRY.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}"}, True
    if s.ended and name != "record_opt_out":
        return {"error": "Call has ended."}, True
    try:
        return fn(s, **args), False
    except ToolError as e:
        return {"error": str(e)}, True
    except (TypeError, KeyError) as e:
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
