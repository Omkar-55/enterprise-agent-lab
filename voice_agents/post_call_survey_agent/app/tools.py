"""Survey tools. Every rule that matters (ranges, consent, who owns a follow-up, privacy) is enforced here,
so the LLM brain and the offline brain behave the same way."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .coder import TAXONOMY, KeywordCoder, owning_team, polarity, redact
from .data import MAX_ATTEMPTS, SURVEY_HOURS, TEAMS
from .scores import parse_resolved, parse_score
from .session import SurveyCall

QUESTIONS = {"csat": (1, 5), "nps": (0, 10)}
CODER = KeywordCoder()
_PROMISE = re.compile(r"\b(refund(ed)?|compensat\w*|discount|waive\w*|free of cost|guarantee\w*|we will pay|money back)\b", re.I)


class ToolError(Exception):
    pass


def _require_identified(s: SurveyCall):
    if not s.memory.get("identified"):
        raise ToolError("Confirm you are speaking with the customer (confirm_identity) before using job details or recording answers.")


def confirm_identity(s: SurveyCall, is_customer: bool) -> dict:
    s.memory["identified"] = bool(is_customer)
    if not is_customer:
        return {"ok": True, "say": "Apologise and end the call. Do not mention the visit, the appliance or the technician."}
    c = s.contact
    return {"ok": True, "first_name": c["first"], "appliance": c["appliance"], "technician": c["tech"], "visit_date": c["visit"]}


def record_answer(s: SurveyCall, question: str, answer_text: str, value: int | str | None = None) -> dict:
    """Store an answer. Give value if you already parsed it; otherwise the tool parses answer_text."""
    _require_identified(s)
    if question in QUESTIONS:
        lo, hi = QUESTIONS[question]
        if value is None:
            sc = parse_score(answer_text, lo, hi)
            if sc.value is None:
                raise ToolError(f"Could not read a {lo}-{hi} score ({sc.reason}). Ask once more, e.g. 'would that be a {lo} to {hi}?'")
            value, note = sc.value, sc.reason
        else:
            note = ""
        value = int(value)
        if not lo <= value <= hi:
            raise ToolError(f"{question} must be {lo}-{hi}.")
        s.answers[question] = value
        return {"ok": True, "question": question, "value": value, "note": note}
    if question == "resolved":
        v = value if value in ("yes", "no", "partial") else parse_resolved(answer_text)
        if v is None:
            raise ToolError("Could not tell if it was fixed. Ask: fully fixed, partly, or not fixed?")
        s.answers["resolved"] = v
        return {"ok": True, "question": "resolved", "value": v}
    raise ToolError("question must be csat, resolved or nps")


def record_reason(s: SurveyCall, verbatim: str) -> dict:
    """Store the customer's reason (PII redacted) and code it against the taxonomy."""
    _require_identified(s)
    clean = redact(verbatim)
    codes = CODER.code(clean)
    s.answers["verbatim"] = (s.answers.get("verbatim", "") + " " + clean).strip()
    s.answers["codes"] = list(dict.fromkeys(s.answers.get("codes", []) + codes))
    return {"ok": True, "codes": codes, "polarity": polarity(codes), "redacted": clean != verbatim,
            "follow_up_needed": needs_follow_up(s), "owning_team": owning_team(s.answers["codes"]),
            "safety": "safety_concern" in codes}


def needs_follow_up(s: SurveyCall) -> bool:
    a = s.answers
    return (a.get("nps") is not None and a["nps"] <= 6) or (a.get("csat") is not None and a["csat"] <= 2) \
        or a.get("resolved") in ("no", "partial") or any(TAXONOMY[c]["polarity"] == "negative" for c in a.get("codes", []))


def create_callback(s: SurveyCall, consent: bool, summary: str, team: str | None = None) -> dict:
    """Open a follow-up ticket. Needs the customer's yes; the team comes from the reason codes."""
    _require_identified(s)
    if not consent:
        raise ToolError("The customer has not agreed to a callback. Ask them first.")
    if not needs_follow_up(s):
        raise ToolError("No follow-up needed for this response.")
    if _PROMISE.search(summary):
        raise ToolError("Don't put refunds, discounts or guarantees in the ticket. Describe the problem; the team decides the remedy.")
    owner = owning_team(s.answers.get("codes", []))
    if team and team != owner:
        raise ToolError(f"This response belongs to {owner} based on its reason codes.")
    a = s.answers
    nps, csat = a.get("nps"), a.get("csat")
    detractor = nps is not None and nps <= 6
    priority = "high" if (a.get("resolved") == "no" and detractor) or (csat is not None and csat <= 1) else "normal"
    t = {"ticket_id": f"FB-{7100 + len(s.tickets) + 1}", "team": owner, "priority": priority,
         "due_within_hours": TEAMS[owner]["sla_hours"] if priority == "normal" else min(TEAMS[owner]["sla_hours"], 4),
         "summary": redact(summary)[:300], "job_id": s.job_id, "codes": a.get("codes", []), "consent": True}
    s.tickets.append(t)
    return {"ok": True, **t, "team_label": TEAMS[owner]["label"]}


def report_safety_issue(s: SurveyCall, description: str) -> dict:
    """Gas, sparks, burning or shock: urgent ticket straight away, no consent question."""
    t = {"ticket_id": f"FB-{7100 + len(s.tickets) + 1}", "team": "safety", "priority": "urgent",
         "due_within_hours": TEAMS["safety"]["sla_hours"], "summary": redact(description)[:300], "job_id": s.job_id,
         "codes": ["safety_concern"], "consent": None}
    s.tickets.append(t)
    gas = bool(re.search(r"\bgas\b", description, re.I))
    advice = ("Don't switch anything on or off, open the windows, leave the house and call 112 from outside."
              if gas else "Switch the appliance off at the wall socket or the main switch and don't use it. If there is fire or smoke, call 112.")
    return {"ok": True, **t, "advice": advice}


def schedule_retry(s: SurveyCall, when: str) -> dict:
    c = s.contact
    if c["attempts"] + 1 >= MAX_ATTEMPTS:
        raise ToolError("This is the last allowed attempt. Thank them and end without a retry.")
    local = s.now.astimezone(ZoneInfo(c["tz"]))
    w = when.lower()
    if "tomorrow" in w:
        at = (local + timedelta(days=1)).replace(hour=18 if "evening" in w else 11, minute=0)
    elif "evening" in w or "night" in w:
        at = local.replace(hour=18, minute=0)
    elif "afternoon" in w:
        at = local.replace(hour=15, minute=0)
    else:
        at = local + timedelta(hours=2)
    if at <= local:
        at = (local + timedelta(days=1)).replace(hour=11, minute=0)
    at = at.replace(hour=min(max(at.hour, SURVEY_HOURS[0]), SURVEY_HOURS[1] - 1), second=0, microsecond=0)
    c["attempts"] += 1
    s.retry_at = at.isoformat()
    day = "today" if at.date() == local.date() else "tomorrow" if (at.date() - local.date()).days == 1 else f"{at:%A}"
    return {"ok": True, "retry_at": s.retry_at, "spoken": f"{day} at {at.strftime('%I').lstrip('0')} {'am' if at.hour < 12 else 'pm'}"}


def opt_out(s: SurveyCall) -> dict:
    s.contact["opted_out"] = True
    s.opted_out = True
    return {"ok": True, "note": "Added to the survey suppression list. Service calls about open jobs are not affected."}


def end_survey(s: SurveyCall, status: str) -> dict:
    if status not in ("completed", "partial", "refused", "wrong_person", "retry", "opted_out"):
        raise ToolError("status must be completed, partial, refused, wrong_person, retry or opted_out")
    if status in ("completed", "partial") and not s.answers:
        raise ToolError("Nothing was recorded, so the survey can't be marked completed or partial. Use refused, retry or wrong_person.")
    s.status, s.ended = status, True
    if status in ("completed", "partial"):
        s.contact["last_surveyed"] = s.now.date().isoformat()
    return {"ok": True, "status": status}


TOOLS = {f.__name__: f for f in [confirm_identity, record_answer, record_reason, create_callback, report_safety_issue,
                                 schedule_retry, opt_out, end_survey]}

TOOL_SCHEMAS = [
    {"name": "confirm_identity", "description": "Record whether the person on the line is the customer. Call before discussing the visit.",
     "input_schema": {"type": "object", "properties": {"is_customer": {"type": "boolean"}}, "required": ["is_customer"]}},
    {"name": "record_answer", "description": "Store an answer to csat (1-5), resolved (yes/no/partial) or nps (0-10). Pass the caller's words; the tool parses spoken numbers.",
     "input_schema": {"type": "object", "properties": {"question": {"type": "string", "enum": ["csat", "resolved", "nps"]},
                      "answer_text": {"type": "string"}, "value": {"type": ["integer", "string", "null"]}}, "required": ["question", "answer_text"]}},
    {"name": "record_reason", "description": "Store the customer's reason for their score (redacted, coded). Returns follow_up_needed, owning_team and safety.",
     "input_schema": {"type": "object", "properties": {"verbatim": {"type": "string"}}, "required": ["verbatim"]}},
    {"name": "create_callback", "description": "Open a follow-up ticket for an unhappy customer who agreed to a callback. Never promise a remedy.",
     "input_schema": {"type": "object", "properties": {"consent": {"type": "boolean"}, "summary": {"type": "string"}, "team": {"type": "string"}}, "required": ["consent", "summary"]}},
    {"name": "report_safety_issue", "description": "Gas smell, sparks, burning smell, shock or smoke: urgent safety ticket at once, and read out the advice it returns.",
     "input_schema": {"type": "object", "properties": {"description": {"type": "string"}}, "required": ["description"]}},
    {"name": "schedule_retry", "description": "The customer asked to be called later. 'when' is their words, e.g. 'this evening'.",
     "input_schema": {"type": "object", "properties": {"when": {"type": "string"}}, "required": ["when"]}},
    {"name": "opt_out", "description": "The customer doesn't want survey calls. Add them to the suppression list.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "end_survey", "description": "End the call with a status.",
     "input_schema": {"type": "object", "properties": {"status": {"type": "string", "enum": ["completed", "partial", "refused", "wrong_person", "retry", "opted_out"]}}, "required": ["status"]}},
]


def run_tool(s: SurveyCall, name: str, args: dict) -> tuple[dict, bool]:
    fn = TOOLS.get(name)
    if not fn:
        return {"error": f"Unknown tool {name}"}, True
    try:
        return fn(s, **args), False
    except ToolError as e:
        return {"error": str(e)}, True
    except TypeError as e:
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
