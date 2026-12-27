"""Helpers that turn speech-to-text output into clean identifiers.

Speech recognisers write "O D four eight two one three", "OD 48213" or
"oh dee 4 8 2 1 3" for the same order number. Normalising this once, before
any tool sees it, removes a whole class of "order not found" failures.
"""

from __future__ import annotations

import re

_DIGIT_WORDS = {
    "zero": "0", "oh": "0", "o": "0", "one": "1", "two": "2", "to": "2", "too": "2",
    "three": "3", "four": "4", "for": "4", "five": "5", "six": "6", "seven": "7",
    "eight": "8", "nine": "9",
}
_STRICT_DIGIT_WORDS = {k: v for k, v in _DIGIT_WORDS.items() if k not in {"o", "oh", "to", "too", "for"}}


def spoken_digits_to_numerals(text: str) -> str:
    """Replace runs of spoken digits ("four eight two") with numerals ("482").

    Ambiguous words ("to", "for", "oh") only count when they sit next to other digits,
    so "I want to return it" is left alone.
    """
    # "last four digits 7890" must not turn into "47890"
    text = re.sub(r"\blast\s+(?:four|4)\b", "lastfour", text, flags=re.I)
    tokens = re.findall(r"[A-Za-z]+|\d+|[^\sA-Za-z\d]+|\s+", text)
    out: list[str] = []
    for i, tok in enumerate(tokens):
        low = tok.lower()
        if low in _STRICT_DIGIT_WORDS:
            out.append(_STRICT_DIGIT_WORDS[low])
            continue
        if low in _DIGIT_WORDS:
            # look at neighbouring non-space tokens
            prev = next((t for t in reversed(tokens[:i]) if not t.isspace()), "")
            nxt = next((t for t in tokens[i + 1:] if not t.isspace()), "")
            # Only a neighbouring *spoken* digit counts: "eight oh four" -> 804,
            # but "calling for 48213" keeps its "for".
            if prev.lower() in _STRICT_DIGIT_WORDS or nxt.lower() in _STRICT_DIGIT_WORDS:
                out.append(_DIGIT_WORDS[low])
                continue
        out.append(tok)
    joined = "".join(out)
    # collapse "4 8 2 1 3" -> "48213"
    return re.sub(r"(?<=\d)[\s-]+(?=\d)", "", joined)


_ORDER_RE = re.compile(r"\b(?:o\s*\.?\s*d|oh\s*dee|order(?:\s+(?:number|id|no\.?))?)\s*[-#:]?\s*(\d{5})\b", re.I)
_BARE_5_RE = re.compile(r"(?<!\d)(\d{5})(?!\d)")


def extract_order_id(text: str, allow_bare: bool = True) -> str | None:
    """Return a canonical order id like "OD48213", or None.

    allow_bare lets a lone five-digit number count, which is right when the agent has
    just asked for the order number and wrong when the caller is reading out a phone number.
    """
    norm = spoken_digits_to_numerals(text)
    m = _ORDER_RE.search(norm)
    if not m and allow_bare and "phone" not in norm.lower():
        m = _BARE_5_RE.search(norm)
    return f"OD{m.group(1)}" if m else None


def extract_last4(text: str, exclude: str | None = None) -> str | None:
    """Find a 4-digit group (phone last four digits) that isn't part of an order id."""
    norm = spoken_digits_to_numerals(text)
    if exclude:
        norm = norm.replace(exclude[2:], " ")
    m = re.search(r"(?<!\d)(\d{4})(?!\d)", norm)
    return m.group(1) if m else None


def canonical_order_id(raw: str) -> str:
    """Accept "od-48213", "48213", "OD 48213" and return "OD48213" (or the cleaned input)."""
    found = extract_order_id(raw)
    if found:
        return found
    return re.sub(r"[^A-Z0-9]", "", raw.upper())
