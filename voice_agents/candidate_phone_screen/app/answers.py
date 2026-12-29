"""Parse spoken screening answers. Unclear answers return None so the agent asks again instead of guessing."""

from __future__ import annotations

import re
from datetime import date, timedelta

from .dates import parse_date

_NUM = {"zero": 0, "no": 0, "one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
        "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "eighteen": 18, "twenty": 20, "couple of": 2, "few": 3}
_YES = re.compile(r"\b(yes|yeah|yep|haan|ha|sure|of course|definitely|i do|i have|i am|i'm|i can|that'?s fine|okay|ok|no problem|fine)\b")
_NO = re.compile(r"\b(no|nope|nahi|not yet|don'?t|do not|haven'?t|can'?t|cannot|i'?m not|under 18|not really)\b")


def yes_no(text: str) -> bool | None:
    t = text.lower()
    if re.search(r"\b(no problem|not a problem|why not)\b", t):
        return True
    no, yes = bool(_NO.search(t)), bool(_YES.search(t))
    if no and not re.search(r"\b(yes|yeah|haan)\b", t):
        return False
    if yes:
        return True
    return None


def shift(text: str) -> str | None:
    t = text.lower()
    found = [s for s in ("morning", "evening", "night") if s in t] + (["any"] if re.search(r"\b(any|either|both|whichever)\b", t) else [])
    return found[0] if len(found) == 1 else ("any" if "any" in found else None)


def months(text: str) -> int | None:
    t = text.lower().replace("-", " ")
    if re.search(r"\b(fresher|no experience|none|never|first job|zero)\b", t):
        return 0
    num = r"(\d+(?:\.\d+)?|" + "|".join(_NUM) + r"|a)"
    both = re.search(r"\b" + num + r"\s*(?:years?|yrs?)\s*(?:and\s+)?" + num + r"\s*months?\b", t)
    if both:
        val = lambda g: 1.0 if g == "a" else float(g) if g[0].isdigit() else _NUM[g]
        return int(round(val(both.group(1)) * 12 + val(both.group(2))))
    m = re.search(r"\b(\d+(?:\.\d+)?|" + "|".join(_NUM) + r")\s*(?:and a half\s+)?(years?|yrs?|months?)\b", t)
    half = bool(re.search(r"and a half|\.5", t))
    if m:
        n = float(m.group(1)) if m.group(1)[0].isdigit() else _NUM[m.group(1)]
        unit = m.group(2)
        if "and a half" in t[m.start():m.end() + 12] and not str(m.group(1)).endswith(".5"):
            n += 0.5
        return int(round(n * (12 if unit.startswith(("y",)) else 1)))
    if re.search(r"\b(one and a half|1\.5) years?\b", t) or (half and "year" in t):
        return 18
    if re.search(r"\b(a year|one year)\b", t):
        return 12
    return None


LANGS = ["kannada", "hindi", "english", "tamil", "telugu", "malayalam", "marathi", "bengali", "urdu", "odia"]


# Spellings that speech-to-text often produces for language names
_LANG_ALIASES = {"kanada": "kannada", "canada": "kannada", "kannad": "kannada", "hindu": "hindi", "tamizh": "tamil",
                 "telegu": "telugu", "malyalam": "malayalam", "bangla": "bengali", "oriya": "odia"}


def languages(text: str) -> list[str] | None:
    t = text.lower()
    for wrong, right in _LANG_ALIASES.items():
        t = re.sub(r"\b" + wrong + r"\b", right, t)
    found = [l for l in LANGS if l in t]
    return found or None


def start_date(text: str, today: date) -> date | None:
    t = text.lower()
    if re.search(r"\b(immediately|right away|right now|asap|any time|anytime|from tomorrow|straight away)\b", t):
        return today + timedelta(days=1)
    m = re.search(r"\b(?:in|after)\s+(\d+|one|two|three|four|a)\s+(weeks?|days?|months?)\b", t)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else _NUM.get(m.group(1), 1)
        unit = m.group(2)
        return today + timedelta(days=n * (30 if unit.startswith("month") else 7 if unit.startswith("week") else 1))
    if re.search(r"\bnext month\b", t):
        return today + timedelta(days=30)
    return parse_date(t, today)


def area(text: str, near: list[str]) -> tuple[str, bool] | None:
    t = re.sub(r"[^a-z ]", " ", text.lower())
    t = re.sub(r"\b(i live in|i stay in|i'm in|near|in|at|the|area|side|staying|living|around)\b", " ", t)
    t = " ".join(t.split())
    if not t:
        return None
    for a in near:
        if a in t or a.replace(" ", "") in t.replace(" ", ""):
            return a, True
    return t[:40], False


def adult(text: str) -> bool | None:
    """18 or older. Only the yes/no is kept; an exact age is never stored."""
    t = text.lower()
    m = re.search(r"\b(?:i am|i'm|im|age is|aged)\s+(\d{1,2})\b|\b(\d{1,2})\s*(?:years?|yrs?)(?: old)?\b", t)
    if m:
        return int(m.group(1) or m.group(2)) >= 18
    if re.search(r"\b(under 18|not 18|below 18|minor|still in school)\b", t):
        return False
    return yes_no(t)
