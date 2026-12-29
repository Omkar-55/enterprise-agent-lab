"""Keep the screen fair and lawful.

1. Candidates sometimes volunteer things a hiring decision must not use (marriage, children, pregnancy,
   religion, caste, health, exact age). Those parts are removed before anything is stored or scored.
2. Anything the agent is about to *say* is checked; a question on a protected topic is blocked and replaced.
"""

from __future__ import annotations

import re

PROTECTED = {
    "family": r"\b(married|unmarried|single|divorced|widow\w*|husband|wife|kids?|children|child|baby|family plans?|start a family)\b",
    "pregnancy": r"\b(pregnan\w*|expecting a baby|maternity)\b",
    "religion_caste": r"\b(religion|religious|hindu|muslim|christian|sikh|jain|caste|community certificate|temple|mosque|church|namaz|pray\w*)\b",
    "health": r"\b(disab\w*|diabet\w*|asthma|surgery|operation|medical condition|illness|medicines?|heart problem|back problem|blood pressure|bp patient|epilep\w*)\b",
    "age": r"\b(\d{2}\s*years? old|my age is|i am \d{2}\b|i'?m \d{2}\b|date of birth|born in (19|20)\d{2})\b",
    "origin": r"\b(native place|originally from|which state are you from|mother tongue)\b",
}
_ASK = re.compile(r"\b(are you|do you|have you|will you|what is your|what'?s your|how old|when were you|which|any)\b", re.I)


def protected_topics(text: str) -> list[str]:
    t = text.lower()
    return [k for k, pat in PROTECTED.items() if re.search(pat, t)]


def redact_for_record(text: str) -> tuple[str, list[str]]:
    """Drop the sentences (or clauses) that carry protected details; keep the rest."""
    topics = protected_topics(text)
    if not topics:
        return text, []
    parts = re.split(r"(?<=[.!?,;])\s+|\s+(?:and|but|also)\s+", text)
    kept = [p for p in parts if not protected_topics(p)]
    out = " ".join(kept).strip()
    return (out + " [personal detail not recorded]").strip(), topics


def check_agent_text(text: str) -> list[str]:
    """Protected topics the agent's reply *asks about*. Empty means safe to say."""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    hits = []
    for s in sentences:
        if "?" in s or _ASK.search(s):
            hits += protected_topics(s)
    return list(dict.fromkeys(hits))
