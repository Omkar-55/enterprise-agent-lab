"""Small parser for spoken dates and times ("on Friday", "the 3rd", "tomorrow at 5 pm").

The LLM brain resolves dates itself (it gets today's date in the prompt); the offline brain uses this.
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_ORD = r"(\d{1,2})(?:st|nd|rd|th)?"


def parse_date(text: str, today: date) -> date | None:
    t = text.lower()
    if "day after tomorrow" in t:
        return today + timedelta(days=2)
    if "tomorrow" in t:
        return today + timedelta(days=1)
    if re.search(r"\b(today|tonight|right now)\b", t):
        return today
    m = re.search(r"\bin (\d+|a|one|two|three|four|five|six|seven) days?\b", t)
    if m:
        words = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}
        return today + timedelta(days=int(words.get(m.group(1), m.group(1))))
    if "next week" in t:
        return today + timedelta(days=7)
    for i, wd in enumerate(_WEEKDAYS):
        if re.search(rf"\b{wd}\b", t):
            ahead = (i - today.weekday()) % 7 or 7
            return today + timedelta(days=ahead)
    for i, mon in enumerate(_MONTHS, 1):
        m = re.search(rf"\b{_ORD}\s+(?:of\s+)?{mon}\b|\b{mon}\s+{_ORD}\b", t)
        if m:
            day = int(m.group(1) or m.group(2))
            year = today.year + (1 if i < today.month else 0)
            try:
                return date(year, i, day)
            except ValueError:
                return None
    m = re.search(rf"\bthe {_ORD}\b|\bon {_ORD}\b", t)
    if m:
        day = int(m.group(1) or m.group(2))
        month, year = (today.month, today.year) if day >= today.day else ((today.month % 12) + 1, today.year + (today.month == 12))
        try:
            return date(year, month, day)
        except ValueError:
            return None
    return None


def parse_time(text: str) -> time | None:
    t = text.lower()
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)", t)
    if m:
        h = int(m.group(1)) % 12 + (12 if m.group(3).startswith("p") else 0)
        return time(h, int(m.group(2) or 0))
    m = re.search(r"\bat (\d{1,2})(?::(\d{2}))?\b", t)
    if m:
        h = int(m.group(1))
        if 1 <= h <= 7:  # "at 5" on a reminder call almost always means 5 pm
            h += 12
        return time(h, int(m.group(2) or 0))
    if "morning" in t:
        return time(10, 0)
    if "afternoon" in t:
        return time(15, 0)
    if "evening" in t:
        return time(18, 0)
    if "night" in t:
        return time(21, 0)
    return None


def parse_datetime(text: str, now: datetime) -> datetime | None:
    d, tm = parse_date(text, now.date()), parse_time(text)
    if d is None and tm is None:
        return None
    return datetime.combine(d or now.date(), tm or time(11, 0))
