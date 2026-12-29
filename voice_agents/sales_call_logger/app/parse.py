"""Reading amounts and dates the way a sales rep says them: "12 lakh", "1.5 crore", "12,00,000", "next Tuesday", "15 Jan",
"end of January". Used by the tools to check that a value really is what the rep said, and by the rules brain."""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from .voicekit import day_mentioned, prepare

MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m} | {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}
_UNIT = {"lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000, "l": 100_000, "crore": 10_000_000, "crores": 10_000_000,
         "cr": 10_000_000, "k": 1_000, "thousand": 1_000}
_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_NUM_WORD = {w: i for i, w in enumerate(_ONES)} | _TENS | {"a": 1, "half": 0.5}


def _words_to_digits(t: str) -> str:
    """'eighteen point five lakh' -> '18.5 lakh', 'twenty five lakh' -> '25 lakh', 'half a crore' -> '0.5 crore'.
    The shared speech clean-up isn't used here: it multiplies "12 lakh" out in a way that loses the 12."""
    t = re.sub(r"\bhalf an? (lakh|crore)\b", r"0.5 \1", t)
    t = re.sub(r"\b(" + "|".join(_TENS) + r")[ -](" + "|".join(_ONES[1:10]) + r")\b", lambda m: str(_TENS[m.group(1)] + _ONES.index(m.group(2))), t)
    t = re.sub(r"\b(" + "|".join(_ONES + list(_TENS)) + r")\b", lambda m: str(_NUM_WORD[m.group(1)]), t)
    return re.sub(r"(\d+) point (\d+)", r"\1.\2", t)


def parse_inr(text: str) -> int | None:
    """The one rupee amount in the text, or None (also None when it names a range or two different amounts)."""
    t = _words_to_digits(text.lower().replace("₹", " "))
    t = re.sub(r"(?<=\d),(?=\d{2,3}\b)", "", t)
    if re.search(r"\b(between \S+ and|\d+(\.\d+)? (to|or) \d+(\.\d+)?)\b", t):
        return None
    found = set()
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|cr|l|k|thousand)?\b", t):
        n, unit = float(m.group(1)), m.group(2)
        if unit:
            found.add(int(round(n * _UNIT[unit])))
        elif n >= 10_000 and not 1900 <= n <= 2100:
            found.add(int(n))
    return found.pop() if len(found) == 1 else None


def parse_day(text: str, today: date) -> date | None:
    t = prepare(text).lower()
    m = re.search(r"\bend of (?:the )?(month|" + "|".join(k for k in MONTHS if len(k) > 2) + r")\b", t)
    if m:
        mo = today.month if m.group(1) == "month" else MONTHS[m.group(1)]
        y = today.year + (1 if mo < today.month else 0)
        return date(y, mo, calendar.monthrange(y, mo)[1])
    mon = "|".join(sorted(MONTHS, key=len, reverse=True))
    m = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({mon})\b|\b({mon}) (\d{{1,2}})(?:st|nd|rd|th)?\b", t)
    if m:
        d, mo = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
        mo, d = MONTHS[mo], int(d)
        y = today.year + (1 if (mo, d) < (today.month, today.day) else 0)
        try:
            return date(y, mo, d)
        except ValueError:
            return None
    if re.search(r"\bnext week\b", t):
        return today + timedelta(days=7 - today.weekday())          # the Monday after
    return day_mentioned(text, today)


def say_inr(n: int | None) -> str:
    if n is None:
        return "not set"
    if n >= 10_000_000:
        return f"{n / 10_000_000:g} crore rupees"
    if n >= 100_000:
        return f"{n / 100_000:g} lakh rupees"
    return f"{n:,} rupees"


def say_day(d: str | None) -> str:
    if not d:
        return "not set"
    x = date.fromisoformat(d)
    return f"{x.day} {calendar.month_name[x.month]}"
