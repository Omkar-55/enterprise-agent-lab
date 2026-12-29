"""CRM tools with the update rules enforced in code, whatever the model says.

- Only the rep's own accounts can be changed; an account owned by someone else is read-only.
- Every change carries the rep's own words, and the value must be what those words say: an amount or a date is
  re-read from the quote in code, a competitor must be on the list, a name or next step must be in the quote. So
  nothing the rep didn't say can be saved.
- A stage needs its fields first: proposal needs an amount; negotiation an amount and a close date; closed won an
  amount and a purchase order number; closed lost a reason.
- Nothing is saved until the changes have been read back to the rep after the last edit, and the rep says yes.
"""

from __future__ import annotations

import re
from datetime import date

from .data import TODAY
from .parse import parse_day, parse_inr, say_day, say_inr


class ToolError(Exception):
    pass


FIELDS = ["stage", "amount_inr", "close_date", "next_step", "next_step_date", "competitor", "decision_maker", "po_number", "loss_reason"]


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOL_SCHEMAS = [
    {"name": "find_account", "description": "Find the rep's account and its open opportunity by name.", "input_schema": _obj({"name": {"type": "string"}}, ["name"])},
    {"name": "propose_change", "description": "Stage one change to the opportunity, with the rep's exact words that say it. Amounts in rupees as a number, dates as YYYY-MM-DD.",
     "input_schema": _obj({"field": {"type": "string", "enum": FIELDS}, "value": {"type": ["string", "integer"]}, "quote": {"type": "string"}}, ["field", "value", "quote"])},
    {"name": "discard_change", "description": "Drop a staged change the rep doesn't want.", "input_schema": _obj({"field": {"type": "string", "enum": FIELDS}}, ["field"])},
    {"name": "check_stage", "description": "What the staged stage still needs before it can be saved.", "input_schema": _obj({}, [])},
    {"name": "get_changes", "description": "The staged changes, old and new, to read back to the rep before saving.", "input_schema": _obj({}, [])},
    {"name": "save_update", "description": "Save the staged changes, only after reading them back and the rep saying yes.", "input_schema": _obj({}, [])},
    {"name": "end_call", "description": "End the debrief: saved, discarded or nothing_to_save.",
     "input_schema": _obj({"reason": {"type": "string", "enum": ["saved", "discarded", "nothing_to_save"]}}, ["reason"])},
]


def _norm(x) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s.]", " ", str(x).lower())).strip()


def _open(s):
    if s.ended:
        raise ToolError("The call has ended.")


def _opp(s) -> dict:
    if not s.st["account"]:
        raise ToolError("Find the account first.")
    return s.st["accounts"][s.st["account"]]["opportunity"]


def find_account(s, name: str) -> dict:
    _open(s)
    q = _norm(name)
    hits = [k for k, a in s.st["accounts"].items() if q and (q in _norm(a["name"]) or any(q == x or x in q.split() for x in a["aliases"]))]
    if len(hits) != 1:
        raise ToolError("No single account matches. Ask which one." if hits else "No account by that name. Ask for the account name.")
    a = s.st["accounts"][hits[0]]
    if a["owner"] != s.st["rep"]["name"]:
        raise ToolError(f"{a['name']} belongs to {a['owner']}. You can't change it; suggest the rep sends them a note.")
    s.st["account"] = hits[0]
    return {"account": a["name"], "opportunity": dict(a["opportunity"])}


def propose_change(s, field: str, value, quote: str) -> dict:
    _open(s)
    opp = _opp(s)
    q = str(quote).strip()
    if not q or not re.search(r"(?<![\w.])" + re.escape(_norm(q)) + r"(?![\w])", _norm(s.rep_words())):    # whole words: "5 lakh" isn't in "9.5 lakh"
        raise ToolError("That quote isn't something the rep said. Use their exact words.")
    if field not in FIELDS:
        raise ToolError(f"Unknown field {field!r}.")
    if field == "amount_inr":
        said = parse_inr(q)
        if said is None or int(value) != said:
            raise ToolError(f"The quote says {say_inr(said) if said else 'no single amount'}; the value must match it.")
        value = said
    elif field in ("close_date", "next_step_date"):
        d = parse_day(q, TODAY)
        if not d or str(value) != d.isoformat():
            raise ToolError(f"The quote gives {d.isoformat() if d else 'no date'}; the value must match it.")
        if d < TODAY:
            raise ToolError("That date has passed.")
    elif field == "stage":
        if value not in s.st["stages"]:
            raise ToolError(f"Stage must be one of {s.st['stages']}.")
    elif field == "competitor":
        hit = next((c for c in s.st["competitors"] if c.lower() == str(value).lower()), None)
        if not hit or hit.lower() not in q.lower():
            raise ToolError(f"Competitor must be one of {s.st['competitors']} and named in the quote.")
        value = hit
    elif field == "po_number":
        if not re.fullmatch(r"PO-?\d{4,8}", str(value).upper()) or re.sub(r"\D", "", str(value)) not in re.sub(r"\D", "", q):
            raise ToolError("A purchase order number looks like PO-12345, and must be in the quote.")
        value = "PO-" + re.sub(r"\D", "", str(value))
    else:                                  # free text: next step, decision maker, loss reason
        if not str(value).strip() or not set(_norm(value).split()) <= set(_norm(q).split()):
            raise ToolError("Use the rep's own words for this, from the quote.")
    s.st["pending"][field] = value
    s.st["quotes"][field] = q
    s.st["read_back"] = False
    return {"staged": field, "value": value, "was": opp.get(field)}


def discard_change(s, field: str) -> dict:
    _open(s)
    s.st["pending"].pop(field, None)
    s.st["quotes"].pop(field, None)
    s.st["read_back"] = False
    return {"discarded": field}


def _missing(s) -> list[str]:
    opp = _opp(s)
    merged = {**opp, **s.st["pending"]}
    return [f for f in s.st["stage_needs"].get(merged["stage"], []) if not merged.get(f)] if "stage" in s.st["pending"] else []


def check_stage(s) -> dict:
    _open(s)
    return {"stage": {**_opp(s), **s.st["pending"]}["stage"], "missing": _missing(s)}


def _say(field, v) -> str:
    if field == "amount_inr":
        return say_inr(v)
    if field.endswith("date"):
        return say_day(v)
    return str(v).replace("_", " ") if v else "not set"


def get_changes(s) -> dict:
    _open(s)
    opp = _opp(s)
    if not s.st["pending"]:
        return {"changes": [], "text": "Nothing to change."}
    s.st["read_back"] = True
    rows = [{"field": f, "was": _say(f, opp.get(f)), "now": _say(f, v)} for f, v in s.st["pending"].items()]
    return {"account": s.st["accounts"][s.st["account"]]["name"], "changes": rows, "missing": _missing(s)}


def save_update(s) -> dict:
    _open(s)
    opp = _opp(s)
    if not s.st["pending"]:
        raise ToolError("Nothing to save.")
    if _missing(s):
        raise ToolError(f"The stage still needs: {_missing(s)}.")
    if not s.st["read_back"]:
        raise ToolError("Read the changes back to the rep (get_changes) and get their yes first.")
    opp.update(s.st["pending"])
    s.st["saved"] = dict(s.st["pending"])
    s.st["pending"] = {}
    s.st["ended"] = "saved"
    s.ended = True
    return {"saved": list(s.st["saved"]), "opportunity": opp["id"]}


def end_call(s, reason: str) -> dict:
    _open(s)
    s.st["ended"], s.ended = reason, True
    return {"ended": reason}


FUNCS = {f.__name__: f for f in (find_account, propose_change, discard_change, check_stage, get_changes, save_update, end_call)}


def run_tool(s, name: str, args: dict) -> tuple[dict, bool]:
    f = FUNCS.get(name)
    if not f:
        return {"error": f"Unknown tool {name}."}, True
    try:
        return f(s, **args), False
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
