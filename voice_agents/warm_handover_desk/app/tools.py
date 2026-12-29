"""Support-desk tools with the handover rules enforced in code, whatever the model says.

- Account details (plan, open ticket, line check) are only read once the caller is verified by account number and
  postcode, with at most two tries, and never for someone calling on the account holder's behalf. An unverified caller can still be handed over, and the brief says so.
- The issue and the caller's mood are recorded with the caller's own words; a quote that isn't something they said
  is refused.
- The brief to the colleague is written in code from what was recorded on this call, never by the model, so it can't
  contain anything the caller didn't say or a tool didn't return. The caller never hears the brief or the mood note.
- The team is chosen from the issue. The caller is only put through after the colleague accepts. If the colleague
  can't take it, the only options are the team's wait time and its callback slots from desk.yaml.
"""

from __future__ import annotations

import re


class ToolError(Exception):
    pass


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOL_SCHEMAS = [
    {"name": "verify_caller", "description": "Check the account number and postcode the caller gave. At most two tries.",
     "input_schema": _obj({"account_id": {"type": "string"}, "postcode": {"type": "string"}}, ["account_id", "postcode"])},
    {"name": "record_issue", "description": "Record why they're calling, with their own words.",
     "input_schema": _obj({"category": {"type": "string", "enum": ["no_internet", "slow_speed", "billing", "moving_home", "cancel", "other"]}, "quote": {"type": "string"}}, ["category", "quote"])},
    {"name": "record_tried", "description": "Record a troubleshooting step and what the caller said happened.",
     "input_schema": _obj({"step": {"type": "string", "enum": ["restart_router", "check_cables", "wired_test"]}, "result": {"type": "string", "enum": ["no_change", "fixed", "not_tried", "unknown"]}}, ["step", "result"])},
    {"name": "check_line", "description": "Run a line check on a verified caller's connection.", "input_schema": _obj({}, [])},
    {"name": "note_mood", "description": "A note for the colleague only (the caller never hears it), with the caller's words that show it.",
     "input_schema": _obj({"level": {"type": "string", "enum": ["calm", "frustrated", "upset"]}, "quote": {"type": "string"}}, ["level", "quote"])},
    {"name": "brief_colleague", "description": "Send the colleague a brief built from what was recorded, and ask them to take the call.", "input_schema": _obj({}, [])},
    {"name": "answer_for_colleague", "description": "Pass the caller's answer to the colleague's question on, in the caller's words.",
     "input_schema": _obj({"quote": {"type": "string"}}, ["quote"])},
    {"name": "connect_caller", "description": "Put the caller through, once the colleague has accepted.", "input_schema": _obj({}, [])},
    {"name": "get_options", "description": "If the colleague can't take the call: the wait time and callback slots you may offer.", "input_schema": _obj({}, [])},
    {"name": "book_callback", "description": "Book one of the team's callback slots, worded exactly as get_options gave it.",
     "input_schema": _obj({"slot": {"type": "string"}}, ["slot"])},
    {"name": "keep_waiting", "description": "The caller would rather hold for the colleague.", "input_schema": _obj({}, [])},
    {"name": "end_call", "description": "End the call: resolved, caller_left or wrong_number.",
     "input_schema": _obj({"reason": {"type": "string", "enum": ["resolved", "caller_left", "wrong_number"]}}, ["reason"])},
]


def _norm(x: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", str(x).lower())).strip()


def _said(s, quote: str) -> str:
    q = str(quote).strip()
    if not q or _norm(q) not in _norm(s.caller_words()):
        raise ToolError("That quote isn't something the caller said. Use their exact words.")
    return q


def _team(s) -> dict:
    return s.st["teams"][s.st["issues"][s.st["issue"]["category"]]["team"]]


def _open(s):
    if s.ended:
        raise ToolError("The call has ended.")


def verify_caller(s, account_id: str, postcode: str) -> dict:
    _open(s)
    st = s.st
    if st["verified"]:
        return {"verified": True, "first_name": s.customer["first"]}
    if st["tries"] >= st["verify_tries"]:
        raise ToolError("No tries left. Carry on unverified; the brief will say so.")
    st["tries"] += 1
    acc, pc = re.sub(r"[^A-Z0-9]", "", str(account_id).upper()), re.sub(r"\D", "", str(postcode))
    c = st["customers"].get(acc)
    if c and c["postcode"] == pc and st["on_behalf"]:
        st.update(account=acc, verified=False)         # right details, but the caller said they're calling for someone else
        return {"verified": False, "reason": "The caller isn't the account holder. Don't discuss the account."}
    if c and c["postcode"] == pc:
        st.update(account=acc, verified=True)
        return {"verified": True, "first_name": c["first"], "plan": c["plan"], "open_ticket": c["open_ticket"]}
    left = st["verify_tries"] - st["tries"]
    if left == 0:
        st["verified"] = False
    return {"verified": False, "tries_left": left}          # never says which of the two didn't match


def record_issue(s, category: str, quote: str) -> dict:
    _open(s)
    if category not in s.st["issues"]:
        raise ToolError(f"Unknown issue {category!r}.")
    s.st["issue"] = {"category": category, "quote": _said(s, quote)}
    return {"recorded": s.st["issues"][category]["label"], "team": s.st["issues"][category]["team"],
            "troubleshooting": list(s.st["troubleshooting"]) if s.st["issues"][category]["team"] == "technical" else []}


def record_tried(s, step: str, result: str) -> dict:
    _open(s)
    if not s.st["issue"]:
        raise ToolError("Record the issue first.")
    if step not in s.st["troubleshooting"] or result not in ("no_change", "fixed", "not_tried", "unknown"):
        raise ToolError("Unknown step or result.")
    s.st["tried"][step] = result
    return {"recorded": s.st["troubleshooting"][step], "result": result}


def check_line(s) -> dict:
    _open(s)
    if not s.st["verified"]:
        raise ToolError("Verify the caller before checking their line.")
    s.st["line"] = dict(s.customer["line_test"])
    return s.st["line"]


def note_mood(s, level: str, quote: str) -> dict:
    _open(s)
    if level not in ("calm", "frustrated", "upset"):
        raise ToolError("Unknown level.")
    s.st["mood"] = {"level": level, "quote": _said(s, quote)}
    return {"noted_for_colleague_only": level}


def brief_text(s) -> str:
    st, c = s.st, s.customer
    if st["verified"] and c:
        who = f"{c['name']}, account {st['account']}, verified by account number and postcode."
    elif st["on_behalf"]:
        who = f"Calling for the account holder (their {st['on_behalf']}). The account details matched, but this isn't the account holder. Treat as not verified."
    elif st["speaker_note"]:
        who = f"Verified as {c['first'] if c else 'the account holder'}, then {st['speaker_note']} took over the call. Treat as not verified."
    else:
        who = "Not verified. Please verify before discussing the account."
    lines = [f"Caller: {who}", f"Issue: {st['issues'][st['issue']['category']]['label']}. In their words: \"{st['issue']['quote']}\""]
    if st["tried"]:
        lines.append("Tried: " + "; ".join(f"{st['troubleshooting'][k].lower()}: {'caller did not know' if v == 'unknown' else v.replace('_', ' ')}" for k, v in st["tried"].items()))
    if st["verified"] and st["line"]:
        lines.append(f"Line check: {st['line']['result']}, {st['line']['detail']}.")
    if st["verified"] and c and c["open_ticket"]:
        t = c["open_ticket"]
        lines.append(f"Open ticket: {t['ref']}, opened {t['opened']}, about {t['about']}.")
    if st["mood"]:
        lines.append(f"Mood: {st['mood']['level']}: \"{st['mood']['quote']}\"")
    lines.append("They've been told a specialist will take the call.")
    return "\n".join(lines)


def brief_colleague(s) -> dict:
    _open(s)
    st = s.st
    if not st["issue"]:
        raise ToolError("Record the issue before briefing a colleague.")
    if st["handover"] and st["handover"]["status"] in ("briefed", "accepted"):
        raise ToolError("Already briefed.")
    team = st["issues"][st["issue"]["category"]]["team"]
    st["handover"] = {"team": team, "colleague": st["teams"][team]["colleague"], "status": "briefed", "brief": brief_text(s)}
    return {"team": team, "colleague": st["handover"]["colleague"], "status": "briefed"}


def answer_for_colleague(s, quote: str) -> dict:
    _open(s)
    if not s.st["pending_question"]:
        raise ToolError("The colleague hasn't asked anything.")
    q = _said(s, quote)
    s.st["colleague_qa"].append({"question": s.st["pending_question"], "answer": q})
    s.st["pending_question"] = None
    return {"passed_on": q}


def connect_caller(s) -> dict:
    _open(s)
    h = s.st["handover"]
    if not h or h["status"] != "accepted":
        raise ToolError("The colleague hasn't accepted the call.")
    s.st["outcome"], s.ended = "connected", True
    return {"connected_to": h["colleague"]}


def get_options(s) -> dict:
    _open(s)
    h = s.st["handover"]
    if not h or h["status"] != "declined":
        raise ToolError("Only if the colleague can't take the call.")
    t = s.st["teams"][h["team"]]
    return {"colleague": h["colleague"], "wait_minutes": t["wait_min"], "callback_slots": t["callback_slots"]}


def book_callback(s, slot: str) -> dict:
    opts = get_options(s)
    if slot not in opts["callback_slots"]:
        raise ToolError(f"Offer only these slots: {opts['callback_slots']}.")
    s.st.update(outcome="callback", callback=slot)
    s.ended = True
    return {"booked": slot, "team": s.st["handover"]["team"]}


def keep_waiting(s) -> dict:
    opts = get_options(s)
    s.st["outcome"], s.ended = "holding", True
    return {"holding_for": opts["colleague"], "wait_minutes": opts["wait_minutes"]}


def end_call(s, reason: str) -> dict:
    _open(s)
    s.st["outcome"], s.ended = reason, True
    return {"ended": reason}


FUNCS = {f.__name__: f for f in (verify_caller, record_issue, record_tried, check_line, note_mood, brief_colleague, answer_for_colleague,
                                  connect_caller, get_options, book_callback, keep_waiting, end_call)}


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
