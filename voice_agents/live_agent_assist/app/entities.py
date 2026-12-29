"""Pull CRM fields out of live speech: account number, meter reading, PIN code, move date, amount.
Also spots card numbers so they can be masked in the transcript before it is stored."""

from __future__ import annotations

import re
from datetime import date

from .dates import parse_date

_DIGIT_WORDS = {"zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
                "six": "6", "seven": "7", "eight": "8", "nine": "9"}


def spoken_digits(text: str) -> str:
    """'four five two one eight' -> '45218'; 'double six' -> '66'. 'oh' only counts next to other digits."""
    t = re.sub(r"\b(double|triple)\s+(\w+)\b",
               lambda m: " ".join([m.group(2)] * (2 if m.group(1).lower() == "double" else 3)), text, flags=re.I)
    toks = re.findall(r"[A-Za-z]+|\d+|[^\sA-Za-z\d]+|\s+", t)
    out = []
    for i, tok in enumerate(toks):
        low = tok.lower()
        if low in _DIGIT_WORDS and low != "oh":
            out.append(_DIGIT_WORDS[low])
        elif low == "oh":
            prev = next((x for x in reversed(toks[:i]) if not x.isspace()), "")
            nxt = next((x for x in toks[i + 1:] if not x.isspace()), "")
            out.append("0" if (prev.lower() in _DIGIT_WORDS or prev.isdigit() or nxt.lower() in _DIGIT_WORDS or nxt.isdigit()) else tok)
        else:
            out.append(tok)
    joined = "".join(out)
    # speech fillers inside a number ("four one um zero two") shouldn't split it
    joined = re.sub(r"(?<=\d)\s+(?:um+|uh+|er+|like|you know|so)\s+(?=\d)", " ", joined, flags=re.I)
    return re.sub(r"(?<=\d)[\s-]+(?=\d)", "", joined)


_CARD = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")


def mask_cards(text: str) -> tuple[str, bool]:
    norm = spoken_digits(text)
    if not _CARD.search(norm):
        return text, False
    return _CARD.sub(lambda m: "XXXX-XXXX-XXXX-" + re.sub(r"\D", "", m.group(0))[-4:], norm), True


def extract(text: str, today: date, asked: str | None = None) -> dict:
    """Fields found in one utterance. Context words, or what the agent just asked for, decide which number is which."""
    t = spoken_digits(text).lower().replace(",", "")
    out: dict = {}
    if asked == "account_number":
        m = re.search(r"(?<!\d)(\d{8})(?!\d)", t)
        if m:
            out["account_number"] = "BP" + m.group(1)
    if asked == "meter_reading":
        m = re.search(r"(?<!\d)(\d{4,6})(?!\d)", t)
        if m:
            out["meter_reading"] = int(m.group(1))
    m = re.search(r"\baccount(?: number)?(?: is|:)?\s*(?:bp)?[- ]?(\d{8})\b", t)
    if m:
        out["account_number"] = "BP" + m.group(1)
    m = re.search(r"\b(?:reading|meter)\b\D{0,20}?(\d{4,6})\b", t)
    if m:
        out["meter_reading"] = int(m.group(1))
    m = re.search(r"(?<!\d)([1-8]\d{5})(?!\d)", t)
    if m and "account_number" not in out and "account" not in t[max(0, m.start() - 20):m.start()] and (not out.get("meter_reading") or str(out["meter_reading"]) != m.group(1)):
        out["new_pin"] = m.group(1)
    m = re.search(r"(?:₹|rs\.?|inr)\s*(\d{2,7})\b|(?<![\d.])(\d{2,7})\s*(?:rupees|rs\b)", t)
    if m:
        out["affordable_amount" if asked == "affordable_amount" else "amount"] = int(m.group(1) or m.group(2))
    if re.search(r"\b(move|moving|shift|leav|handover|keys)\w*", t):
        d = parse_date(t, today)
        if d:
            out["move_date"] = d.isoformat()
    return out
