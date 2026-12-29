"""From "do peti chai patti aur paanch case namak" to [(2 cases, tea), (5 cases, salt)].

Shop owners order the way they talk: several items in one breath, English and Hindi mixed,
brand nicknames, "peti" and "box" for case. This module splits an utterance into line items,
reads the quantity and unit, and matches the item against the catalogue with a confidence
so the agent can ask when two products are equally likely.
"""

from __future__ import annotations

import difflib
import re

_NUM = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "twenty five": 25, "thirty": 30, "forty": 40, "fifty": 50,
    "a": 1, "an": 1, "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "che": 6,
    "saat": 7, "aath": 8, "nau": 9, "das": 10, "barah": 12, "pandrah": 15, "bees": 20, "pachees": 25, "tees": 30,
}
_CASE_UNITS = r"(cases?|case|box(?:es)?|cartons?|peti|petis|crates?|bundles?)"
_PIECE_UNITS = r"(packets?|packs?|pieces?|pcs|units?|bottles?|bags?)"
_SPLIT = re.compile(r"\s*(?:,|;|\band\b|\baur\b|\bplus\b|\balso\b|\bthen\b)\s*", re.I)
_FILLER = re.compile(r"\b(please|send|give|me|i|need|want|of|the|bhej|bhejo|dena|do|chahiye|add|order|some|also|and|more|"
                     r"another|for|my|shop|kar|karo|de|dijiye|ji|bhai|sir|madam|hai|cases?|box(es)?|cartons?|peti|petis|"
                     r"crates?|bundles?|packets?|packs?|pieces?|pcs|units?|bottles?|bags?)\b", re.I)


def _num_value(tok: str) -> int | None:
    if tok.isdigit():
        return int(tok)
    return _NUM.get(tok.lower())


_NUMWORD = r"(\d+|" + "|".join(sorted(_NUM, key=len, reverse=True)) + r")"
_SELF_FIX = re.compile(r"[,.]?\s*\b(?:no wait|no no|actually|sorry|i mean|nahi nahi|nahi)\b[,.]?\s*(?:make (?:that|it)\s+)?"
                       + _NUMWORD + r"(?:\s+(?:cases?|peti|box(?:es)?))?\s*$", re.I)


def apply_self_correction(text: str) -> str:
    """'5 cases atta, no wait, make that 3' -> '3 cases atta': the caller fixed the number in the same breath."""
    m = _SELF_FIX.search(text)
    if not m:
        return text
    head = text[: m.start()]
    nums = list(re.finditer(r"\b" + _NUMWORD + r"\b(?=\s+\S)", head, re.I))
    if not nums:
        return text
    last = nums[-1]
    return head[: last.start()] + m.group(1) + head[last.end():]


def split_items(text: str) -> list[str]:
    return [p for p in _SPLIT.split(text) if p and p.strip()]


def parse_segment(seg: str) -> dict | None:
    """Return {'qty', 'unit': 'case'|'piece', 'phrase'} or None if there is no quantity."""
    s = seg.lower().strip()
    s = s.replace("twenty five", "25")
    # speech-to-text often writes "four cases" as "for cases" and "two cases" as "to cases"
    s = re.sub(rf"\bfor\s+(?={_CASE_UNITS})", "4 ", s)
    s = re.sub(rf"\b(to|too)\s+(?={_CASE_UNITS})", "2 ", s)
    m = re.search(rf"\b(\d+|{'|'.join(sorted(_NUM, key=len, reverse=True))})\s+{_CASE_UNITS}\b", s)
    unit = "case"
    if not m:
        m = re.search(rf"\b(\d+|{'|'.join(sorted(_NUM, key=len, reverse=True))})\s+{_PIECE_UNITS}\b", s)
        unit = "piece"
    if not m:  # "10 tea" with no unit: cases are the default trading unit
        m = re.search(r"\b(\d+)\b", s)
        unit = "case"
    if not m:
        return None
    qty = _num_value(m.group(1))
    if not qty:
        return None
    phrase = (s[: m.start()] + " " + s[m.end():]).strip()
    phrase = re.sub(r"\s+", " ", _FILLER.sub(" ", phrase)).strip(" .?!")
    return {"qty": qty, "unit": unit, "phrase": phrase}


def match_item(phrase: str, items: dict) -> list[dict]:
    """Rank catalogue items for a spoken phrase. Exact alias hits beat fuzzy matches; longer aliases beat shorter."""
    p = phrase.lower().strip()
    if not p:
        return []
    scored = []
    for sku, it in items.items():
        names = [it["name"].lower(), *[a.lower() for a in it["aliases"]]]
        best = 0.0
        for n in names:
            if re.search(rf"\b{re.escape(n)}\b", p) or p == n:
                best = max(best, 0.7 + min(0.3, len(n) / 60))
            else:
                best = max(best, 0.8 * difflib.SequenceMatcher(None, p, n).ratio())
        if sku.lower() == p:
            best = 1.0
        scored.append({"sku": sku, "name": it["name"], "score": round(best, 3)})
    scored.sort(key=lambda r: -r["score"])
    return [r for r in scored if r["score"] >= 0.45][:3]


def is_ambiguous(matches: list[dict]) -> bool:
    return len(matches) >= 2 and matches[0]["score"] - matches[1]["score"] < 0.06
