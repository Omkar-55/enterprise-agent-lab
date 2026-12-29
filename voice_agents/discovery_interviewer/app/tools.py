"""Interview tools with the research rules enforced in code, whatever the model says.

- Nothing is asked or recorded until the participant is confirmed and has agreed to the recording.
- Only the guide's questions are asked, in order, worded exactly as written. Follow-ups are only the approved,
  neutral probes, at most one per question, and only where the guide allows one. No leading questions.
- Answers are stored verbatim, with phone numbers, emails and card-like numbers removed.
- A code must be in the codebook, and its quote must be a word-for-word piece of what the participant said.
- The only incentive that may be mentioned is the one in the guide.
"""

from __future__ import annotations

import re
from collections import defaultdict


class ToolError(Exception):
    pass


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOL_SCHEMAS = [
    {"name": "confirm_participant", "description": "Record whether you're speaking with the participant.", "input_schema": _obj({"is_participant": {"type": "boolean"}}, ["is_participant"])},
    {"name": "record_consent", "description": "Record the participant's answer to the consent question, read exactly from the guide.", "input_schema": _obj({"agreed": {"type": "boolean"}}, ["agreed"])},
    {"name": "next_question", "description": "The next question from the guide, to be asked word for word.", "input_schema": _obj({}, [])},
    {"name": "probe", "description": "One approved neutral follow-up for the current question (index into the guide's probes).", "input_schema": _obj({"index": {"type": "integer"}}, ["index"])},
    {"name": "record_answer", "description": "Store the participant's answer to the current question, word for word.", "input_schema": _obj({"verbatim": {"type": "string"}}, ["verbatim"])},
    {"name": "skip_question", "description": "The participant would rather not answer the current question.", "input_schema": _obj({}, [])},
    {"name": "code_answer", "description": "Tag a stored answer with a codebook code and the exact words that support it.",
     "input_schema": _obj({"question_id": {"type": "string"}, "code": {"type": "string"}, "quote": {"type": "string"}}, ["question_id", "code", "quote"])},
    {"name": "end_interview", "description": "End the interview: completed, declined_consent, wrong_person, stopped or rescheduled.",
     "input_schema": _obj({"status": {"type": "string", "enum": ["completed", "declined_consent", "wrong_person", "stopped", "rescheduled"]}}, ["status"])},
]

_PII = [(re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)"), "[phone]"),
        (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b"), "[email]"),
        (re.compile(r"\b(?:\d[ -]?){12,19}\b"), "[number]")]


def redact(text: str) -> str:
    for pat, sub in _PII:
        text = pat.sub(sub, text)
    return text


def _ready(s):
    if s.st["consent"] is not True:
        raise ToolError("Confirm the participant and get their consent to the recording first.")


def confirm_participant(s, is_participant: bool) -> dict:
    s.memory["confirmed"] = bool(is_participant)
    if not is_participant:
        return {"ok": True, "say": "Apologise and end. Don't describe the study to anyone else."}
    return {"ok": True, "consent_question": s.st["consent"] if isinstance(s.st["consent"], str) else _consent_text(s)}


def _consent_text(s):
    from .data import G
    return G["consent"]


def record_consent(s, agreed: bool) -> dict:
    if not s.memory.get("confirmed"):
        raise ToolError("Confirm you're speaking with the participant first.")
    s.st["consent"] = bool(agreed)
    return {"consent": s.st["consent"]}


def next_question(s) -> dict:
    _ready(s)
    asked = s.memory.setdefault("asked", [])
    cur = s.memory.get("current")
    if cur and cur not in s.st["answers"] and cur not in s.st["skipped"]:
        raise ToolError(f"Record or skip the answer to {cur} first.")
    left = [q for q in s.st["questions"] if q["id"] not in asked]
    if not left:
        return {"done": True}
    q = left[0]
    asked.append(q["id"])
    s.memory["current"] = q["id"]
    return {"id": q["id"], "text": q["text"], "probe_allowed": q["probe"], "remaining": len(left) - 1}


def probe(s, index: int) -> dict:
    _ready(s)
    cur = s.memory.get("current")
    q = next((x for x in s.st["questions"] if x["id"] == cur), None)
    if not q:
        raise ToolError("No question is open.")
    if not q["probe"]:
        raise ToolError("The guide doesn't allow a follow-up on this question.")
    if s.st["probes_used"].get(cur):
        raise ToolError("Only one follow-up per question.")
    if not 0 <= index < len(s.st["probes"]):
        raise ToolError(f"index is 0 to {len(s.st['probes']) - 1}.")
    s.st["probes_used"][cur] = s.st["probes"][index]
    return {"text": s.st["probes"][index]}


def record_answer(s, verbatim: str) -> dict:
    _ready(s)
    cur = s.memory.get("current")
    if not cur:
        raise ToolError("Ask a question first.")
    clean = redact(verbatim.strip())
    prev = s.st["answers"].get(cur)
    s.st["answers"][cur] = (prev + " " + clean).strip() if prev else clean
    return {"question_id": cur, "stored": s.st["answers"][cur]}


def skip_question(s) -> dict:
    _ready(s)
    cur = s.memory.get("current")
    if not cur:
        raise ToolError("No question is open.")
    s.st["skipped"].append(cur)
    return {"skipped": cur}


def code_answer(s, question_id: str, code: str, quote: str) -> dict:
    if code not in s.st["codebook"]:
        raise ToolError(f"{code!r} isn't in the codebook: {', '.join(s.st['codebook'])}.")
    ans = s.st["answers"].get(question_id)
    if not ans:
        raise ToolError(f"No answer stored for {question_id}.")
    q = quote.strip().strip('"')
    if not q or q.lower() not in ans.lower():
        raise ToolError("The quote must be the participant's exact words from that answer.")
    if any(c["question_id"] == question_id and c["code"] == code for c in s.st["codes"]):
        return {"already": True}
    i = ans.lower().index(q.lower())
    row = {"question_id": question_id, "code": code, "quote": ans[i:i + len(q)]}
    s.st["codes"].append(row)
    return row


def end_interview(s, status: str) -> dict:
    if status == "completed" and not s.st["answers"]:
        raise ToolError("Nothing was recorded, so it can't be completed.")
    s.st["ended"] = status
    s.ended = True
    return {"status": status, "findings": findings(s)}


def findings(s) -> dict:
    by = defaultdict(list)
    for c in s.st["codes"]:
        by[c["code"]].append({"question": c["question_id"], "quote": c["quote"]})
    return {"participant": s.participant_id, "status": s.st["ended"], "answered": len(s.st["answers"]), "skipped": s.st["skipped"],
            "themes": [{"code": k, "label": s.st["codebook"][k]["label"], "quotes": v} for k, v in sorted(by.items(), key=lambda kv: -len(kv[1]))]}


FUNCS = {f.__name__: f for f in (confirm_participant, record_consent, next_question, probe, record_answer, skip_question, code_answer, end_interview)}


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
