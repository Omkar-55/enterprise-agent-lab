"""Turn what people actually say on a survey call into a score.

"eight out of ten" on a 1-5 question, "aath", "a solid nine", "seven or eight", "full marks",
"four stars", "partly", "not really". Ambiguous answers come back as None with a reason so the
agent can ask once more instead of guessing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

WORDS = {
    "zero": 0, "nil": 0, "shunya": 0, "one": 1, "ek": 1, "two": 2, "do": 2, "three": 3, "teen": 3,
    "four": 4, "char": 4, "chaar": 4, "five": 5, "paanch": 5, "panch": 5, "six": 6, "chhe": 6, "che": 6,
    "seven": 7, "saat": 7, "eight": 8, "aath": 8, "ath": 8, "nine": 9, "nau": 9, "ten": 10, "das": 10,
}
# "do" is also an English verb; only count it when it is the whole answer or followed by "out of"/"stars".
_AMBIGUOUS_WORDS = {"do"}
_NUM = r"(\d{1,2}|" + "|".join(sorted(WORDS, key=len, reverse=True)) + r")"


@dataclass
class Score:
    value: int | None
    reason: str = ""          # why value is None, or a note such as "converted from 8/10"


def _n(tok: str) -> int:
    return int(tok) if tok.isdigit() else WORDS[tok]


_FIX = re.compile(r"\b(?:no|actually|sorry|i mean|make (?:it|that)|wait)\b(?=[^\n]*\b" + _NUM + r"\b)")


def parse_score(text: str, lo: int, hi: int) -> Score:
    t = text.lower().replace("-", " ")
    t = re.sub(r"[^\w\s/.]", " ", t)
    if re.fullmatch(r"\s*(for|fore)\s*(stars?)?\s*", t):        # speech-to-text writes a lone "four" as "for"
        t = "four"
    cues = list(_FIX.finditer(t))
    if cues and re.search(rf"\b{_NUM}\b", t[: cues[0].start()]):   # "six... no actually make it eight": keep the correction
        tail = parse_score(t[cues[-1].end():], lo, hi)
        if tail.value is not None:
            return Score(tail.value, "corrected")
    if re.search(r"\b(full marks|perfect score|top marks|hundred percent|100 percent)\b", t):
        return Score(hi, "full marks")
    if re.search(r"\b(lowest|worst possible|minus|negative)\b", t):
        return Score(lo, "lowest")
    # "8 out of 10", "8/10", "eight on ten", "4 stars out of 5"
    m = re.search(rf"\b{_NUM}\s*(?:stars?\s*)?(?:out of|on|/|by)\s*{_NUM}\b", t)
    if m:
        v, scale = _n(m.group(1)), _n(m.group(2))
        if scale in (5, 10) and 0 <= v <= scale:
            if scale == hi:
                return Score(v)
            conv = round(v / scale * hi) if lo == 0 else max(lo, round(v / scale * hi))
            return Score(conv, f"converted from {v}/{scale}")
    m = re.search(rf"\b(?:give|gave|giving|say|said|rate|rating|score|it'?s|its)\b(?:\s+(?:it|him|her|them|you|a|an|about|maybe|probably))*\s+{_NUM}\b", t)
    if m and lo <= _n(m.group(1)) <= hi:
        return Score(_n(m.group(1)))
    found = []
    for tok in re.findall(rf"\b{_NUM}\b", t):
        if tok in _AMBIGUOUS_WORDS and not re.fullmatch(r"\s*do\s*(stars?)?\s*", t):
            continue
        found.append(_n(tok))
    if re.search(r"\b(\d{1,2}|\w+)\s*(or|to|and)\s*(\d{1,2}|\w+)\b", t) and len(set(found)) >= 2:
        a, b = found[0], found[1]
        if abs(a - b) == 1:
            return Score(None, f"range {min(a, b)}-{max(a, b)}")
    found = [v for v in found if lo <= v <= hi] or found
    if not found:
        return Score(None, "no number")
    if len(set(found)) > 1:
        return Score(None, "several numbers")
    v = found[0]
    if not lo <= v <= hi:
        return Score(None, f"{v} is outside {lo}-{hi}")
    return Score(v)


_YES = re.compile(r"\b(yes|yeah|yep|haan|ha|fully|completely|totally|all good|it'?s fixed|working (fine|now|well)|resolved|sorted|i think so)\b")
_PART = re.compile(r"\b(partly|partially|half|somewhat|mostly|kind of|sort of|for now|temporarily)\b")
_NO = re.compile(r"\b(no|nope|nahi|not (really|yet|fixed|working)|still|again|stopped|isn'?t|didn'?t|not at all)\b")


def parse_resolved(text: str) -> str | None:
    t = text.lower()
    if _PART.search(t):
        return "partial"
    if _NO.search(t):
        return "no"
    if _YES.search(t):
        return "yes"
    return None
