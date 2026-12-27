"""Spoken numbers to digits: "nineteen ninety one" -> 1991, "eighteen thousand six hundred" stays rough,
"four thousand two hundred" -> 4200. Bin-code helpers are unused here."""

from __future__ import annotations

import re

_UNITS = {"zero": 0, "oh": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
_TEENS = {"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
          "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_NUMBER_WORDS = set(_UNITS) | set(_TEENS) | set(_TENS) | {"hundred", "thousand"}


def _group_to_digits(words: list[str]) -> str:
    """Convert a run of number words to a digit string.

    Spoken digit-by-digit ("one two zero three") concatenates; "forty eight" adds;
    "one hundred twenty" multiplies; "one twenty" is read the Indian way as 120.
    """
    if "thousand" in words:
        k = words.index("thousand")
        left = int(_group_to_digits(words[:k]) or "1")
        right = _group_to_digits(words[k + 1:]) if k + 1 < len(words) else "0"
        return str(left * 1000 + int(right or 0))
    parts: list[str] = []
    i = 0
    while i < len(words):
        w = words[i]
        if w in _TENS:
            val = _TENS[w]
            if i + 1 < len(words) and words[i + 1] in _UNITS and words[i + 1] not in {"zero", "oh"}:
                val += _UNITS[words[i + 1]]
                i += 1
            parts.append(str(val))
        elif w in _TEENS:
            parts.append(str(_TEENS[w]))
        elif w == "hundred":
            base = int(parts.pop()) if parts else 1
            rest = 0
            if i + 1 < len(words) and words[i + 1] not in {"hundred"}:
                sub = _group_to_digits(words[i + 1:])
                rest = int(sub) if sub and int(sub) < 100 else 0
                if rest:
                    parts.append(str(base * 100 + rest))
                    return "".join(parts)
            parts.append(str(base * 100 + rest))
        else:
            parts.append(str(_UNITS[w]))
        i += 1
    return "".join(parts)


def words_to_numbers(text: str) -> str:
    # "and" inside "one hundred and twenty" is dropped
    text = re.sub(r"\bhundred and\b", "hundred", text, flags=re.I)
    tokens = re.findall(r"[A-Za-z]+|\d+|\S", text)
    out: list[str] = []
    run: list[str] = []

    def flush():
        if run:
            # a lone "oh" is just "oh", not zero
            out.append(run[0] if run == ["oh"] else _group_to_digits(run))
            run.clear()

    for tok in tokens:
        if tok.lower() in _NUMBER_WORDS:
            run.append(tok.lower())
        else:
            flush()
            out.append(tok)
    flush()
    s = " ".join(out)
    return re.sub(r"\s+([,.?!])", r"\1", s)


_BIN_RE = re.compile(r"\b([A-Ha-h])\s*-?\s*(\d{2})\s*-?\s*(\d{2})\b")
_BIN_HINT = re.compile(r"\b(bin|location|rack|aisle|slot|at|from|in)\s*$", re.I)


def extract_bin(text: str) -> str | None:
    """Find a bin code like A12-03. A lowercase single letter only counts after a word such as
    'bin' or 'at', so the article in "a 12 pack" isn't read as aisle A."""
    norm = words_to_numbers(text)
    for m in _BIN_RE.finditer(norm):
        letter = m.group(1)
        if letter.isupper() or _BIN_HINT.search(norm[: m.start()]):
            return f"{letter.upper()}{m.group(2)}-{m.group(3)}"
    return None


def extract_numbers(text: str, skip_bin: bool = True) -> list[int]:
    norm = words_to_numbers(text)
    if skip_bin:
        norm = _BIN_RE.sub(" ", norm)
    return [int(n) for n in re.findall(r"(?<![\w-])(\d+)(?![\w-])", norm)]
