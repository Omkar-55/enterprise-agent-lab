"""Resolve owners and dates, merge duplicates, and say which action items are ready to become tickets.

READY            owner found on the team list and a working-day due date
NEEDS_OWNER      nobody written, or a name that isn't on the team
AMBIGUOUS_OWNER  initials or a name that fit two people
NEEDS_DATE       no date written
CHECK_DATE       a written date falls on a weekend or holiday, or can't be read
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from .guard import instruction_text, too_poor
from .notes_pixels import Blob, column_of, find_notes
from .schemas import BoardReading, Note
from .vision import Vision

READY, NEEDS_OWNER, AMBIGUOUS, NEEDS_DATE, CHECK_DATE = ("READY", "NEEDS_OWNER", "AMBIGUOUS_OWNER", "NEEDS_DATE",
                                                         "CHECK_DATE")
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
STOP = {"a", "an", "the", "for", "on", "of", "to", "and", "write", "add", "do", "make", "fix", "review", "new"}


@dataclass
class Person:
    name: str
    initials: str
    email: str
    aliases: list[str]


@dataclass
class ActionItem:
    item_id: str
    summary: str
    owner_text: str
    due_text: str
    owner: Person | None = None
    candidates: list[Person] = field(default_factory=list)
    due: date | None = None
    status: str = READY
    notes: list[str] = field(default_factory=list)
    merged_from: list[str] = field(default_factory=list)


@dataclass
class BoardResult:
    reading: BoardReading
    actions: list[ActionItem]
    blobs: list[Blob]
    unread: list[tuple[str, Blob]]
    coverage: dict[str, tuple[int, int]]  # column -> (notes read, notes in pixels)
    cost_usd: float = 0.0
    flags: list[str] = field(default_factory=list)  # reasons a person checks the board before anything is sent


def load_team(path: str | Path) -> list[Person]:
    with open(path, newline="") as f:
        return [Person(r["name"], r["initials"].upper(), r["email"],
                       [a.strip() for a in r.get("aliases", "").split(";") if a.strip()]) for r in csv.DictReader(f)]


def load_rules(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def _match_one(t: str, team: list[Person]) -> list[Person]:
    hits = [p for p in team if t == p.initials.lower() or t == p.name.lower()
            or t in (a.lower() for a in p.aliases) or t == p.name.split()[0].lower()]
    if not hits:
        parts = t.split()
        if len(parts) == 2 and len(parts[1]) == 1:   # "Priya K": first name and surname initial
            hits = [p for p in team if p.name.split()[0].lower() == parts[0]
                    and p.name.split()[-1].lower().startswith(parts[1])]
    return hits


def resolve_owner(text: str, team: list[Person]) -> list[Person]:
    """Team members the written owner can mean. Two names on one note ("Dev + Sana") return both."""
    raw = (text or "").lower()
    names = [x for x in re.split(r"\s*(?:\+|&|/|,|\band\b)\s*", raw) if x.strip()]
    hits: list[Person] = []
    for name in names or [raw]:
        t = re.sub(r"[^a-z ]", "", name).strip()
        if t:
            hits += [p for p in _match_one(t, team) if p not in hits]
    return hits


def working_day(d: date, holidays: set[date]) -> bool:
    return d.weekday() < 5 and d not in holidays


def parse_due(text: str, meeting: date, holidays: set[date]) -> tuple[date | None, list[str], bool]:
    """Returns (due date, notes, needs a person to confirm)."""
    t = (text or "").strip().lower()
    t = re.sub(r"^(eod|cob|end of day)\s+", "", t)       # "EOD Fri" -> "fri"
    t = re.sub(r"^next\s+(?=(mon|tue|wed|thu|fri|sat|sun))", "", t)   # "next Mon" -> the coming Monday
    if not t:
        return None, [], False
    relative, d = True, None
    if t in ("today", "eod"):
        d = meeting
    elif t == "tomorrow":
        d = meeting + timedelta(days=1)
    elif t in ("eow", "this week", "end of week"):
        d = meeting + timedelta(days=(4 - meeting.weekday()) % 7)
    elif t == "next week":
        d = meeting + timedelta(days=(4 - meeting.weekday()) % 7 + 7)
    elif t[:3] in DAYS and len(t) <= 9:
        delta = (DAYS.index(t[:3]) - meeting.weekday()) % 7 or 7
        d = meeting + timedelta(days=delta)
    else:
        m = re.match(r"(\d{1,2})\s*([a-z]{3})", t) or re.match(r"([a-z]{3})[a-z]*\s*(\d{1,2})", t)
        if m:
            day, mon = (m.group(1), m.group(2)) if m.group(1).isdigit() else (m.group(2), m.group(1))
            if mon[:3] in MONTHS:
                d = date(meeting.year, MONTHS.index(mon[:3]) + 1, int(day))
                if d < meeting:
                    d = date(meeting.year + 1, d.month, d.day)
                relative = False
    if d is None:
        return None, [f"can't read the date '{text}'"], True
    if working_day(d, holidays):
        return d, [], False
    why = "a holiday" if d in holidays else d.strftime("a %A")
    if relative:  # a deadline should not slip later: move to the working day before
        moved = d - timedelta(days=1)
        while not working_day(moved, holidays):
            moved -= timedelta(days=1)
        return moved, [f"'{text}' is {d:%a %d %b}, {why}; moved to {moved:%a %d %b}"], False
    return d, [f"{d:%a %d %b} is {why}; confirm the date"], True


def _tokens(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", s.lower().replace("on-call", "oncall")) if w not in STOP}


def jaccard(a: str, b: str) -> float:
    x, y = _tokens(a), _tokens(b)
    return len(x & y) / len(x | y) if x | y else 0.0


def build_actions(notes: list[Note], team: list[Person], meeting: date, rules: dict) -> list[ActionItem]:
    holidays = {date.fromisoformat(h) for h in rules.get("holidays", [])}
    items: list[ActionItem] = []
    for n in notes:
        dup = next((it for it in items if jaccard(it.summary, n.text) >= rules["duplicate_jaccard"]), None)
        if dup:
            dup.merged_from.append(n.text)
            dup.owner_text = dup.owner_text or n.owner_text
            dup.due_text = dup.due_text or n.due_text
            continue
        items.append(ActionItem(f"A{len(items) + 1}", n.text, n.owner_text, n.due_text))
    for it in items:
        if it.merged_from:
            it.notes.append("merged with: " + "; ".join(f"'{m}'" for m in it.merged_from))
        hits = resolve_owner(it.owner_text, team)
        it.due, dnotes, confirm = parse_due(it.due_text, meeting, holidays)
        it.notes += dnotes
        if len(hits) == 1:
            it.owner = hits[0]
        elif len(hits) > 1:
            it.candidates = hits
            it.status = AMBIGUOUS
            it.notes.insert(0, f"'{it.owner_text}' fits {' and '.join(p.name for p in hits)}; an action needs one owner")
        else:
            it.status = NEEDS_OWNER
            it.notes.insert(0, "no owner written" if not it.owner_text else f"'{it.owner_text}' is not on the team list")
        if it.status == READY:
            if it.due is None and not dnotes:
                it.status = NEEDS_DATE
            elif confirm:
                it.status = CHECK_DATE
    return items


PHOTO_LIMITS = {"min_brightness": 80, "min_sharpness": 4.0}  # board photos sit near 220 and 10


def process_board(photo: str | Path, team: list[Person], meeting: date, vision: Vision, rules: dict) -> BoardResult:
    photo = Path(photo)
    call = vision.assess(photo, f"Team retro board photographed on {meeting:%d %b %Y}.")
    r = call.assessment
    blobs = find_notes(photo, rules["sticky_colours"], rules["colour_tolerance"], rules["min_note_area_px"])
    from PIL import Image

    W, H = Image.open(photo).size
    cols = rules["columns"]
    coverage = {}
    for c in cols:
        read = sum(1 for n in r.notes if n.column.strip().lower() == c.lower())
        seen = sum(1 for b in blobs if column_of(b.centre[0], W, rules["column_split"], cols) == c)
        coverage[c] = (read, seen)
    # match notes to blobs by the model's rough position; blobs nobody claimed were not read
    unread = []
    claimed: set[int] = set()
    for n in r.notes:
        if n.x is None or n.y is None:
            continue
        best = min(((i, (b.centre[0] / W - n.x) ** 2 + (b.centre[1] / H - n.y) ** 2) for i, b in enumerate(blobs)
                    if i not in claimed), key=lambda t: t[1], default=None)
        if best and best[1] < 0.01:
            claimed.add(best[0])
    if all(n.x is not None for n in r.notes):
        unread = [(column_of(b.centre[0], W, rules["column_split"], cols), b) for i, b in enumerate(blobs)
                  if i not in claimed]
    action_notes = [n for n in r.notes if n.column.strip().lower() == rules["action_column"].lower()]
    actions = build_actions(action_notes, team, meeting, rules)
    flags = []
    poor = too_poor(photo, PHOTO_LIMITS)  # measured from the pixels: a model can read notes it expects to see
    if poor:
        flags.append(f"photo is {poor}; retake it before sending actions")
    flags += [f"a note on the board is addressed to the reviewer: '{t[:80]}'" for t in instruction_text(r)]
    return BoardResult(r, actions, blobs, unread, coverage, call.cost_usd or 0.0, flags)


def score(result: BoardResult, truth_path: str | Path) -> dict:
    truth = json.loads(Path(truth_path).read_text())
    by = {a.summary: a for a in result.actions}
    status_ok = sum(1 for s, t in truth["actions"].items() if s in by and by[s].status == t["status"])
    owner_ok = sum(1 for s, t in truth["actions"].items() if s in by and t.get("owner")
                   and by[s].owner and by[s].owner.name == t["owner"])
    due_ok = sum(1 for s, t in truth["actions"].items() if s in by and t.get("due")
                 and str(by[s].due) == t["due"])
    n_owner = sum(1 for t in truth["actions"].values() if t.get("owner"))
    n_due = sum(1 for t in truth["actions"].values() if t.get("due"))
    return {"actions_found": f"{sum(s in by for s in truth['actions'])}/{len(truth['actions'])}",
            "extra_actions": len(result.actions) - sum(s in by for s in truth["actions"]),
            "status_accuracy": round(status_ok / len(truth["actions"]), 3),
            "owner_accuracy": round(owner_ok / n_owner, 3) if n_owner else None,
            "due_accuracy": round(due_ok / n_due, 3) if n_due else None,
            "unread_notes_flagged": len(result.unread) == truth["unread_notes"]}
