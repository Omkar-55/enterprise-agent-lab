"""Read the product lead's changes to the plan.

  "We must ship SSO this quarter for the Northwind deal"  -> pin R2
  "Defer the dashboard redesign"                           -> drop R10
  "Mobile loses one engineer in February"                  -> Mobile -1
  "Weigh revenue more" / "back to plain RICE"              -> scoring mode

A model may read other wordings, but the item must be one in the backlog and named in the
message (by a word people use for it), and a change in engineers must be written as a number.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from a2ui_kit.llm import LLM
from a2ui_kit import guard

from roadmap import BACKLOG, BY_ID, TEAMS

NUM = {"one": 1, "an": 1, "a": 1, "two": 2, "three": 3}


@dataclass
class Change:
    action: str = ""  # pin | drop | unpin | restore | capacity | mode | ""
    item: str = ""
    team: str = ""
    delta: int = 0
    mode: str = ""
    ambiguous: list | None = None
    source: str = "rules"


def find_items(text: str) -> list[str]:
    t = text.lower()
    hits = [i.id for i in BACKLOG if any(re.search(r"\b" + re.escape(w) + r"\b", t) for w in i.words)]
    return hits


def rule_change(text: str) -> Change:
    t = text.lower()
    if re.search(r"\b(revenue|arr|money|deal size)\b", t) and re.search(r"\b(weigh|weight|prioriti[sz]e|favou?r|more|by)\b", t):
        return Change(action="mode", mode="revenue")
    if re.search(r"\b(plain|pure|just|back to)\b.*\brice\b|\brice only\b", t):
        return Change(action="mode", mode="rice")
    people = r"(\d+|one|an|a|two|three)\s+(?:more\s+|new\s+|extra\s+)?(?:engineers?|devs?|developers?|people|persons?)"
    m = re.search(r"\b(mobile|web|platform)\b[^.]*?\b(loses|lose|losing|gains|gain|gets|getting|adds|add|adding|hires?|hiring)\b[^.]*?\b" + people + r"\b", t)
    if m:
        n = int(m.group(3)) if m.group(3).isdigit() else NUM[m.group(3)]
        sign = -1 if m.group(2).startswith("los") else 1
        return Change(action="capacity", team=m.group(1).capitalize(), delta=sign * n)
    m = re.search(r"\b" + people + r"\b[^.]*?\b(leaving|leave|leaves|left|quit|joining|join|joins|moving to|move to)\b[^.]*?\b(mobile|web|platform)\b", t)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else NUM[m.group(1)]
        sign = -1 if m.group(2).startswith(("leav", "left", "quit")) else 1
        return Change(action="capacity", team=m.group(3).capitalize(), delta=sign * n)
    items = find_items(text)
    if not items:
        return Change()
    if len(items) > 1:
        return Change(action="", ambiguous=items)
    if re.search(r"\b(un-?pin|no longer (need|must)|don't need)\b", t):
        return Change(action="unpin", item=items[0])
    if re.search(r"\b(bring back|restore|reconsider|un-?defer)\b", t):
        return Change(action="restore", item=items[0])
    if re.search(r"\b(drop|defer|cut|remove|exclude|skip|park|postpone|delay|hold off|push\b.*\bout|next quarter|"
                 r"not this quarter|let's not|not do|won't do)\b", t):
        return Change(action="drop", item=items[0])
    if re.search(r"\b(pin|must|commit|include|need|needs|add|ship|keep|has to|have to|required|essential|critical)\b", t):
        return Change(action="pin", item=items[0])
    return Change()


SCHEMA = {"type": "object", "properties": {
    "action": {"type": "string", "enum": ["pin", "drop", "unpin", "restore", "capacity", "mode", ""]},
    "item": {"type": "string", "enum": [*BY_ID, ""]},
    "team": {"type": "string", "enum": [*TEAMS, ""]},
    "delta": {"type": "integer"},
    "mode": {"type": "string", "enum": ["rice", "revenue", ""]}},
    "required": ["action", "item", "team", "delta", "mode"], "additionalProperties": False}


def llm_change(llm: LLM, text: str) -> Change:
    system = ("A product lead changes a quarterly roadmap. Classify: pin (must be in the plan), drop (defer), unpin, "
              "restore, capacity (a team gains or loses engineers: delta), mode (revenue = weigh by ARR; rice = plain), "
              "or empty. Backlog: " + "; ".join(f"{i.id} {i.title} ({i.team})" for i in BACKLOG))
    raw = llm.complete_json(system, text, SCHEMA)
    c = Change(action=raw.get("action") or "", source="model")
    if c.action in ("pin", "drop", "unpin", "restore"):
        item = raw.get("item") or ""
        if item not in BY_ID or item not in find_items(text):
            return Change(source="model")  # the item must be named in the message
        c.item = item
    elif c.action == "capacity":
        d = raw.get("delta") or 0
        nums = {int(n) for n in re.findall(r"\d+", text)} | {v for k, v in NUM.items() if re.search(rf"\b{k}\b", text.lower())}
        if raw.get("team") not in TEAMS or abs(d) not in nums or not d:
            return Change(source="model")
        c.team, c.delta = raw["team"], d
    elif c.action == "mode":
        c.mode = raw.get("mode") or ""
    return c

# Words that can flip a change ("don't pin", "everything except", "unless", "what if"): ask instead of acting.
# The phrases in HANDLED are ones rule_change already reads correctly.
GUARD_KINDS = ("negation", "exception", "condition", "hypothetical")
HANDLED = (r"\b(?:no longer (?:need|must)|don't need)\b(?:.*\banymore\b)?", r"\blet's not\b", r"\bnot this quarter\b",
           r"\bnot do\b", r"\bwon't do\b")
EXAMPLE = "Defer the dashboard redesign"


def hold(text: str) -> guard.Hold | None:
    return guard.check(text, GUARD_KINDS, HANDLED)
