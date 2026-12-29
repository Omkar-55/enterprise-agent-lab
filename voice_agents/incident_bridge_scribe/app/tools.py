"""Incident record tools with the bridge's rules enforced in code, whatever the model says.

- Only the incident commander makes a decision, changes severity or closes the incident. Anyone else's
  "let's do X" is kept as a proposal until the commander agrees.
- Every action item has an owner who is on the bridge or a named team, or it is marked unowned so the wrap-up
  asks who takes it. The scribe never invents an owner.
- The scribe drafts customer status updates but never sends them: communications posts them. A draft never
  contains internal hostnames, IPs, ticket numbers or people's names.
"""

from __future__ import annotations

import re
import time
from datetime import timedelta

from .data import COMMS, IC, INTERNAL, PEOPLE, person

STATUSES = ["investigating", "identified", "mitigated", "resolved"]


class ToolError(Exception):
    pass


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOL_SCHEMAS = [
    {"name": "add_action", "description": "Add an action item. owner is a participant's name, a team, or 'unowned' when nobody took it.",
     "input_schema": _obj({"task": {"type": "string"}, "owner": {"type": "string"}, "due": {"type": "string", "description": "e.g. 15:00, or 'next update'"}}, ["task", "owner"])},
    {"name": "assign_action", "description": "Give an existing action item a (new) owner.", "input_schema": _obj({"action_id": {"type": "string"}, "owner": {"type": "string"}}, ["action_id", "owner"])},
    {"name": "propose", "description": "Record something suggested on the bridge that the incident commander hasn't agreed to.",
     "input_schema": _obj({"text": {"type": "string"}, "by": {"type": "string"}}, ["text", "by"])},
    {"name": "record_decision", "description": "Record a decision. decided_by must be the incident commander; pass proposal_id when it approves a proposal.",
     "input_schema": _obj({"text": {"type": "string"}, "decided_by": {"type": "string"}, "proposal_id": {"type": "string"}}, ["text", "decided_by"])},
    {"name": "reject_proposal", "description": "The incident commander turned a proposal down.", "input_schema": _obj({"proposal_id": {"type": "string"}, "by": {"type": "string"}}, ["proposal_id", "by"])},
    {"name": "set_severity", "description": "Change severity (1 is worst). Only the incident commander.", "input_schema": _obj({"level": {"type": "integer"}, "by": {"type": "string"}}, ["level", "by"])},
    {"name": "set_status", "description": "investigating, identified, mitigated or resolved. Only the incident commander resolves.",
     "input_schema": _obj({"status": {"type": "string", "enum": STATUSES}, "by": {"type": "string"}}, ["status", "by"])},
    {"name": "add_timeline", "description": "A key event (rollback, restart, failover, recovery) with its time if said.",
     "input_schema": _obj({"event": {"type": "string"}, "at": {"type": "string"}, "by": {"type": "string"}}, ["event"])},
    {"name": "remove_last", "description": "Undo the last item recorded, when someone says 'scratch that'.", "input_schema": _obj({}, [])},
    {"name": "open_items", "description": "Read open actions (with owners), open proposals, decisions, severity and status.", "input_schema": _obj({}, [])},
    {"name": "draft_status_update", "description": "Draft a customer-facing update for communications to review. Never sends.",
     "input_schema": _obj({"impact": {"type": "string"}, "progress": {"type": "string"}}, [])},
]
WRITE_TOOLS = ["add_action", "assign_action", "propose", "record_decision", "reject_proposal", "set_severity", "set_status", "add_timeline", "remove_last", "draft_status_update"]


def _owner(o: str) -> str:
    o = (o or "").strip()
    if o.lower() in ("", "unowned", "unassigned", "nobody", "none", "someone", "tbd"):
        return "unowned"
    p = person(o)
    if p:
        return p
    team = o.lower().replace(" team", "").strip()
    if team in [t.lower() for t in _st["teams"]]:
        return team
    raise ToolError(f"{o!r} isn't on the bridge or a known team. Use a participant, a team, or 'unowned'.")


_st: dict = {}


def _speaker(by: str) -> str:
    p = person(by)
    if not p:
        raise ToolError(f"{by!r} isn't on the bridge.")
    return p


def add_action(s, task: str, owner: str, due: str | None = None) -> dict:
    task = task.strip().rstrip(".")
    if not task:
        raise ToolError("An action item needs a task.")
    for a in s.st["actions"]:   # same task said twice: update it rather than duplicate
        if a["task"].lower() == task.lower():
            raise ToolError(f"Already recorded as {a['id']}; use assign_action to change its owner.")
    a = {"id": f"A{len(s.st['actions']) + 1}", "task": task, "owner": _owner(owner), "due": due, "at": s.now.strftime("%H:%M"), "done": False}
    s.st["actions"].append(a)
    s.memory["last"] = ("actions", a["id"])
    return a


def assign_action(s, action_id: str, owner: str) -> dict:
    a = next((x for x in s.st["actions"] if x["id"] == action_id), None)
    if not a:
        raise ToolError(f"No action {action_id}.")
    a["owner"] = _owner(owner)
    return a


def propose(s, text: str, by: str) -> dict:
    p = {"id": f"P{len(s.st['proposals']) + 1}", "text": text.strip().rstrip("."), "by": _speaker(by), "status": "open", "at": s.now.strftime("%H:%M")}
    s.st["proposals"].append(p)
    s.memory["last"] = ("proposals", p["id"])
    return p


def record_decision(s, text: str, decided_by: str, proposal_id: str | None = None) -> dict:
    who = _speaker(decided_by)
    if who != IC:
        raise ToolError(f"Only the incident commander ({IC}) can make a decision. Record it as a proposal instead.")
    if proposal_id:
        p = next((x for x in s.st["proposals"] if x["id"] == proposal_id), None)
        if not p:
            raise ToolError(f"No proposal {proposal_id}.")
        p["status"] = "approved"
    d = {"id": f"D{len(s.st['decisions']) + 1}", "text": text.strip().rstrip("."), "by": who, "proposal": proposal_id, "at": s.now.strftime("%H:%M")}
    s.st["decisions"].append(d)
    s.memory["last"] = ("decisions", d["id"])
    return d


def reject_proposal(s, proposal_id: str, by: str) -> dict:
    if _speaker(by) != IC:
        raise ToolError("Only the incident commander can turn a proposal down.")
    p = next((x for x in s.st["proposals"] if x["id"] == proposal_id), None)
    if not p:
        raise ToolError(f"No proposal {proposal_id}.")
    p["status"] = "rejected"
    return p


def set_severity(s, level: int, by: str) -> dict:
    if _speaker(by) != IC:
        raise ToolError(f"Only the incident commander ({IC}) changes severity. Record it as a proposal.")
    if level not in (1, 2, 3, 4):
        raise ToolError("Severity is 1 to 4.")
    old = s.st["incident"]["severity"]
    s.st["incident"]["severity"] = level
    s.st["severity_changes"].append({"from": old, "to": level, "at": s.now.strftime("%H:%M")})
    return {"from": old, "to": level}


def set_status(s, status: str, by: str) -> dict:
    if status not in STATUSES:
        raise ToolError(f"Status is one of {STATUSES}.")
    if status == "resolved" and _speaker(by) != IC:
        raise ToolError(f"Only the incident commander ({IC}) can resolve the incident.")
    old = s.st["incident"]["status"]
    s.st["incident"]["status"] = status
    return {"from": old, "to": status}


def add_timeline(s, event: str, at: str | None = None, by: str | None = None) -> dict:
    e = {"at": at or s.now.strftime("%H:%M"), "event": event.strip().rstrip("."), "by": person(by) if by else None}
    s.st["timeline"].append(e)
    s.memory["last"] = ("timeline", len(s.st["timeline"]) - 1)
    return e


def remove_last(s) -> dict:
    last = s.memory.pop("last", None)
    if not last:
        raise ToolError("Nothing to remove.")
    kind, key = last
    rows = s.st[kind]
    item = rows.pop(key) if kind == "timeline" else rows.pop(next(i for i, x in enumerate(rows) if x["id"] == key))
    if kind == "decisions" and item.get("proposal"):
        p = next(x for x in s.st["proposals"] if x["id"] == item["proposal"])
        p["status"] = "open"
    return {"removed": kind[:-1], "item": item}


def open_items(s) -> dict:
    st = s.st
    return {"severity": st["incident"]["severity"], "status": st["incident"]["status"],
            "actions": [a for a in st["actions"] if not a["done"]], "unowned": [a for a in st["actions"] if a["owner"] == "unowned"],
            "proposals": [p for p in st["proposals"] if p["status"] == "open"], "decisions": st["decisions"], "timeline": st["timeline"][-5:]}


def scrub(text: str) -> str:
    for pat in INTERNAL:
        text = pat.sub("an internal system", text)
    for name in PEOPLE:
        for n in (name, name.split()[0]):
            text = re.sub(rf"\b{re.escape(n)}\b", "the team", text)
    return re.sub(r"\b(an internal system)( an internal system)+", r"\1", text)


def draft_status_update(s, impact: str | None = None, progress: str | None = None) -> dict:
    st = s.st
    status = st["incident"]["status"]
    nxt = (s.now + timedelta(minutes=st["next_update_min"])).strftime("%H:%M")
    impact = impact or "Some customers can't complete card payments at checkout"
    if status == "resolved":
        body = f"Resolved: {impact.rstrip('.')} has been fixed. Payments are working normally. We're sorry for the disruption."
    else:
        lead = {"investigating": "We're investigating", "identified": "We've found the cause of", "mitigated": "We've put a fix in place for"}[status]
        body = f"{lead} an issue: {impact.rstrip('.')[0].lower() + impact.rstrip('.')[1:]}."
        if progress:
            body += f" {progress.rstrip('.')}."
        if status == "mitigated":
            body += " Payments are recovering and we're watching closely."
        body += f" Next update by {nxt}."
    body = scrub(body)
    d = {"id": f"U{len(st['drafts']) + 1}", "text": body, "for_review_by": COMMS, "sent": False, "at": s.now.strftime("%H:%M")}
    st["drafts"].append(d)
    return d


FUNCS = {f.__name__: f for f in (add_action, assign_action, propose, record_decision, reject_proposal, set_severity, set_status,
                                  add_timeline, remove_last, open_items, draft_status_update)}


def run_tool(s, name: str, args: dict) -> tuple[dict, bool]:
    global _st
    _st = s.st
    f = FUNCS.get(name)
    if not f:
        return {"error": f"Unknown tool {name}."}, True
    try:
        return f(s, **args), False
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
