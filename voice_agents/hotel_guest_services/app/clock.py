"""Spoken clock times: "2 pm", "half past six", "6:30 tomorrow", "noon", "two o'clock"."""

from __future__ import annotations

import re
from datetime import datetime, time, timedelta

_W = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
      "eleven": 11, "twelve": 12}
_N = r"(\d{1,2}|" + "|".join(_W) + ")"


def _n(x: str) -> int:
    return int(x) if x.isdigit() else _W[x]


def parse_clock(text: str, default_pm: bool = False) -> time | None:
    t = text.lower().replace(".", "")
    if re.search(r"\bnoon|midday\b", t):
        return time(12, 0)
    if "midnight" in t:
        return time(0, 0)
    m = re.search(rf"\bhalf past {_N}\b", t)
    if m:
        h, mi = _n(m.group(1)), 30
    else:
        m = re.search(rf"\bquarter (past|to) {_N}\b", t)
        if m:
            h = _n(m.group(2)) - (1 if m.group(1) == "to" else 0)
            mi = 15 if m.group(1) == "past" else 45
        else:
            m = re.search(rf"\b{_N}(?::(\d{{2}})|\s+(thirty|fifteen|forty five))?\s*(am|pm|o'?\s?clock|in the morning|in the evening|at night|tonight)?\b", t)
            if not m or not (m.group(4) or m.group(2) or m.group(3) or re.search(r"\b(at|by|until|till|for)\s+" + re.escape(m.group(0).split()[0]), t)):
                return None
            h = _n(m.group(1))
            mi = int(m.group(2)) if m.group(2) else {"thirty": 30, "fifteen": 15, "forty five": 45}.get(m.group(3) or "", 0)
            suffix = m.group(4) or ""
            if suffix in ("pm", "in the evening", "at night", "tonight") and h < 12:
                h += 12
            elif suffix in ("am", "in the morning") and h == 12:
                h = 0
            elif re.search(r"\bmorning\b", t) and h == 12:
                h = 0
            elif re.search(r"\b(evening|night|afternoon)\b", t) and h < 12:
                h += 12
            elif not suffix.startswith(("am", "pm", "in", "at", "tonight")) and not re.search(r"\bmorning\b", t) and default_pm and 1 <= h <= 7:
                h += 12
            if h > 23 or mi > 59:
                return None
            return time(h, mi)
    suffix_pm = bool(re.search(r"\b(pm|evening|night)\b", t))
    if suffix_pm and h < 12:
        h += 12
    return time(h % 24, mi)


def next_occurrence(t: time, now: datetime, tomorrow: bool = False) -> datetime:
    dt = datetime.combine(now.date() + timedelta(days=1 if tomorrow else 0), t)
    return dt if dt > now else dt + timedelta(days=1)


def say_time(t: time) -> str:
    h = t.hour % 12 or 12
    return f"{h}{':' + format(t.minute, '02d') if t.minute else ''} {'am' if t.hour < 12 else 'pm'}"
