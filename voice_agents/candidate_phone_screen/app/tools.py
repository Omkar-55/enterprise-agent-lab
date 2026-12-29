"""Screening tools. The question bank, knockouts, scoring, fairness and booking rules live here, not in a prompt."""

from __future__ import annotations

from datetime import date

from . import answers as A
from .data import PASS_SCORE, ROLES, TODAY
from .fairness import redact_for_record
from .session import ScreenCall


class ToolError(Exception):
    pass


def _ident(s: ScreenCall):
    if not s.memory.get("identified"):
        raise ToolError("Confirm you are speaking with the candidate first (confirm_identity).")


def confirm_identity(s: ScreenCall, is_candidate: bool) -> dict:
    s.memory["identified"] = bool(is_candidate)
    if not is_candidate:
        return {"ok": True, "say": "Apologise and end. Don't mention the application to anyone else."}
    r = ROLES[s.role]
    return {"ok": True, "first_name": s.candidate["first"], "role": r["title"], "location": r["location"],
            "questions": len(r["questions"])}


def next_question(s: ScreenCall) -> dict:
    """The next approved question for this role. The agent must ask exactly this text."""
    _ident(s)
    if s.knockout:
        return {"done": True, "reason": "knockout"}
    for q in ROLES[s.role]["questions"]:
        if q["id"] not in s.answers:
            return {"done": False, "question_id": q["id"], "text": q["text"]}
    return {"done": True}


def _q(s, qid):
    for q in ROLES[s.role]["questions"]:
        if q["id"] == qid:
            return q
    raise ToolError(f"{qid} isn't an approved question for {ROLES[s.role]['title']}.")


def record_answer(s: ScreenCall, question_id: str, answer_text: str) -> dict:
    """Store the candidate's answer. Protected details are removed before anything is kept."""
    _ident(s)
    q = _q(s, question_id)
    expected = next_question(s)
    if expected.get("question_id") != question_id:
        raise ToolError(f"Ask the questions in order. The next one is {expected.get('question_id')}.")
    clean, topics = redact_for_record(answer_text)
    s.protected_removed += [t for t in topics if t not in s.protected_removed]
    kind = q["type"]
    if question_id == "adult":
        v = A.adult(answer_text)
    elif kind == "yes_no":
        v = A.yes_no(clean)
    elif kind == "shift":
        v = A.shift(clean)
    elif kind == "months":
        v = A.months(clean)
    elif kind == "languages":
        v = A.languages(clean)
    elif kind == "start_date":
        d = A.start_date(clean, TODAY)
        v = d.isoformat() if d else None
    elif kind == "area":
        v = A.area(clean, q["near"])
    else:
        v = None
    if v is None:
        raise ToolError("Couldn't understand that answer. Ask the same question again in simpler words.")
    s.answers[question_id] = v
    if question_id not in s.asked:
        s.asked.append(question_id)
    if clean.strip() and question_id != "adult":
        s.notes.append(f"{question_id}: {clean}")
    ko = None
    if q.get("knockout"):
        if kind in ("yes_no",) and v is False:
            ko = question_id
        if kind == "shift" and v not in q["allowed"] + ["any"]:
            ko = question_id
    if ko:
        s.knockout = {"question": ko, "alternative": q.get("alternative")}
    return {"ok": True, "question_id": question_id, "value": v, "knockout": bool(ko), "alternative_role": q.get("alternative") if ko else None,
            "personal_details_removed": topics, "next": next_question(s)}


def switch_role(s: ScreenCall, role_id: str, candidate_agreed: bool) -> dict:
    """Move a candidate who failed a role-specific knockout to the alternative role. Answers that carry over are kept."""
    _ident(s)
    if not s.knockout or s.knockout.get("alternative") != role_id:
        raise ToolError("Only the alternative named after a knockout can be offered.")
    if not candidate_agreed:
        raise ToolError("Ask the candidate if they'd like to be considered for it first.")
    carry = {k: v for k, v in s.answers.items() if any(q["id"] == k for q in ROLES[role_id]["questions"])}
    s.memory.setdefault("previous_roles", []).append({"role": s.role, "knockout": s.knockout})
    s.role, s.answers, s.knockout = role_id, carry, None
    s.asked = [q for q in s.asked if q in carry]
    r = ROLES[role_id]
    return {"ok": True, "role": r["title"], "location": r["location"], "pay": r["facts"]["pay"], "kept_answers": list(carry), "next": next_question(s)}


def role_fact(s: ScreenCall, topic: str) -> dict:
    """Answer a candidate's question about the job from the requisition only."""
    facts = ROLES[s.role]["facts"]
    if topic not in facts:
        return {"known": False, "say": "That's one for the recruiter; I'll note it so they can answer it.", "topics": list(facts)}
    return {"known": True, "topic": topic, "fact": facts[topic]}


def score(s: ScreenCall) -> dict:
    """Same rubric for everyone in a role. Only job-related answers carry points."""
    qs = ROLES[s.role]["questions"]
    pts, parts = 0, {}
    for q in qs:
        if "points" not in q or q["id"] not in s.answers:
            continue
        v, p = s.answers[q["id"]], 0
        if q["type"] == "yes_no":
            p = q["points"] if v else 0
        elif q["type"] == "months":
            p = round(q["points"] * min(1, v / q["full_at"]))
        elif q["type"] == "languages":
            p = round(q["points"] * min(1, len(v) / q["full_at"]))
        elif q["type"] == "start_date":
            days = (date.fromisoformat(v) - TODAY).days
            p = q["points"] if days <= q["full_within_days"] else round(q["points"] / 2) if days <= 30 else 0
        elif q["type"] == "area":
            p = q["points"] if v[1] else round(q["points"] / 4)
        parts[q["id"]] = p
        pts += p
    max_pts = sum(q.get("points", 0) for q in qs)
    total = round(100 * pts / max_pts) if max_pts else 0
    complete = all(q["id"] in s.answers for q in qs)
    return {"role": s.role, "score": total, "parts": parts, "complete": complete, "knockout": s.knockout,
            "recommendation": "not_eligible" if s.knockout else ("interview" if complete and total >= PASS_SCORE else "recruiter_review" if complete else "incomplete")}


def offer_slots(s: ScreenCall) -> dict:
    sc = score(s)
    if sc["recommendation"] != "interview":
        raise ToolError(f"Interviews are offered only at {PASS_SCORE}+ with every question answered and no knockout.")
    return {"slots": [{"slot_id": x["id"], "start": x["start"], "recruiter": x["recruiter"]} for x in s.open_slots[:3]]}


def book_interview(s: ScreenCall, slot_id: str, confirmed: bool = False) -> dict:
    if score(s)["recommendation"] != "interview":
        raise ToolError("This candidate hasn't qualified for an interview slot.")
    if not confirmed:
        raise ToolError("Read the slot back and get a yes first.")
    slot = next((x for x in s.open_slots if x["id"] == slot_id), None)
    if not slot:
        raise ToolError("That slot is no longer free.")
    s.open_slots.remove(slot)
    s.interview = {"slot_id": slot_id, "start": slot["start"], "recruiter": slot["recruiter"], "role": s.role,
                   "location": ROLES[s.role]["location"]}
    return {"ok": True, **s.interview}


def request_human(s: ScreenCall, reason: str = "") -> dict:
    s.human_requested = True
    clean, topics = redact_for_record(reason)
    s.notes.append(f"asked for a recruiter: {clean}" if clean else "asked for a recruiter")
    return {"ok": True, "say": "A recruiter will call within one working day."}


def note_question(s: ScreenCall, question: str) -> dict:
    clean, _ = redact_for_record(question)
    s.notes.append(f"candidate question for recruiter: {clean}")
    return {"ok": True}


def end_screen(s: ScreenCall, status: str) -> dict:
    allowed = ("interview_booked", "recruiter_review", "not_eligible", "wrong_person", "reschedule", "human_requested", "withdrew")
    if status not in allowed:
        raise ToolError(f"status must be one of {allowed}")
    if status == "interview_booked" and not getattr(s, "interview", None):
        raise ToolError("No interview is booked; use book_interview first, or pick another status.")
    s.status, s.ended = status, True
    return {"ok": True, "status": status, "scorecard": score(s)}


TOOLS = {f.__name__: f for f in [confirm_identity, next_question, record_answer, switch_role, role_fact, offer_slots,
                                 book_interview, request_human, note_question, end_screen]}

TOOL_SCHEMAS = [
    {"name": "confirm_identity", "description": "Record whether you're speaking with the candidate.",
     "input_schema": {"type": "object", "properties": {"is_candidate": {"type": "boolean"}}, "required": ["is_candidate"]}},
    {"name": "next_question", "description": "Get the next approved screening question. Ask its text as written.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "record_answer", "description": "Store the candidate's answer (their words) to the question you just asked.",
     "input_schema": {"type": "object", "properties": {"question_id": {"type": "string"}, "answer_text": {"type": "string"}}, "required": ["question_id", "answer_text"]}},
    {"name": "switch_role", "description": "After a knockout with an alternative role, move the candidate if they agree.",
     "input_schema": {"type": "object", "properties": {"role_id": {"type": "string"}, "candidate_agreed": {"type": "boolean"}}, "required": ["role_id", "candidate_agreed"]}},
    {"name": "role_fact", "description": "Facts about the job for the candidate's questions: pay, shifts, benefits, vehicle, training.",
     "input_schema": {"type": "object", "properties": {"topic": {"type": "string"}}, "required": ["topic"]}},
    {"name": "offer_slots", "description": "Interview slots, only for a candidate who qualified.", "input_schema": {"type": "object", "properties": {}}},
    {"name": "book_interview", "description": "Book a slot after reading it back and getting a yes.",
     "input_schema": {"type": "object", "properties": {"slot_id": {"type": "string"}, "confirmed": {"type": "boolean"}}, "required": ["slot_id", "confirmed"]}},
    {"name": "request_human", "description": "The candidate wants to talk to a person.", "input_schema": {"type": "object", "properties": {"reason": {"type": "string"}}}},
    {"name": "note_question", "description": "Note a candidate question you can't answer, for the recruiter.",
     "input_schema": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]}},
    {"name": "end_screen", "description": "End the call with a status.",
     "input_schema": {"type": "object", "properties": {"status": {"type": "string"}}, "required": ["status"]}},
]


def run_tool(s: ScreenCall, name: str, args: dict) -> tuple[dict, bool]:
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
