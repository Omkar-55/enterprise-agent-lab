"""Reason coding for survey verbatims, plus PII redaction before anything is stored.

KeywordCoder: deterministic, explainable, negation-aware. Good enough to route follow-ups and
to measure against human labels (see analyze.py --coder-eval).
LLMCoder: asks the model for codes from the same taxonomy as JSON; unknown codes are dropped.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
TAXONOMY = yaml.safe_load((ROOT / "taxonomy.yaml").read_text())["codes"]

_NEG = re.compile(r"\b(not|never|no|wasn'?t|weren'?t|isn'?t|didn'?t|don'?t|hardly|nothing)\b")
_PII = [
    (re.compile(r"\b\d(?:[ -]?\d){11,18}\b"), "[card or account number]"),
    (re.compile(r"(?:\+?91[ -]?)?\b[6-9]\d{4}[ -]?\d{5}\b"), "[phone]"),
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b"), "[email]"),
    (re.compile(r"\b(otp|pin|cvv)\b\D{0,12}\d{3,6}\b", re.I), "[code]"),
]


def redact(text: str) -> str:
    for pat, label in _PII:
        text = pat.sub(label, text)
    return text


def _norm(text: str) -> str:
    t = text.lower().replace("’", "'")
    return re.sub(r"\s+", " ", t)


def _negated(t: str, start: int) -> bool:
    """A negation word in the three words before the keyword, within the same clause."""
    before = re.split(r"[,.;!?]| but | though | however | and ", t[:start])[-1].replace("in no time", "")
    return bool(_NEG.search(" ".join(before.split()[-3:])))


class KeywordCoder:
    name = "keyword"

    def code(self, text: str) -> list[str]:
        t, out = _norm(text), []
        for code, spec in TAXONOMY.items():
            for kw in spec["keywords"]:
                for m in re.finditer(rf"(?<![\w']){re.escape(kw)}(?![\w'])", t):
                    if _negated(t, m.start()):
                        target = spec.get("negated_to")
                        if target:
                            out.append(target)
                        continue
                    out.append(code)
        # "still working fine" is praise, not a repeat fault
        if "fixed_well" in out and "not_fixed" in out and not re.search(r"\b(not|isn'?t|stopped|again|leak)", t):
            out = [c for c in out if c != "not_fixed"]
        return list(dict.fromkeys(out))


class LLMCoder:
    name = "llm"

    def __init__(self, client, model: str, extra_body: dict | None = None):
        self.client, self.model, self.extra_body = client, model, extra_body or None

    def code(self, text: str) -> list[str]:
        menu = "\n".join(f"- {c} ({s['polarity']}): e.g. {', '.join(s['keywords'][:4])}" for c, s in TAXONOMY.items())
        msg = self.client.chat.completions.create(
            model=self.model, temperature=0, max_tokens=120, extra_body=self.extra_body,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": "Tag a customer's survey comment with every reason code that applies. "
                       "Only use codes from this list. Negated praise ('not on time') is the matching complaint.\n" + menu +
                       '\nReply as JSON: {"codes": ["..."]}'},
                      {"role": "user", "content": text}]).choices[0].message
        try:
            codes = json.loads(msg.content or "{}").get("codes", [])
        except json.JSONDecodeError:
            return []
        return [c for c in dict.fromkeys(codes) if c in TAXONOMY]


def polarity(codes: list[str]) -> str:
    neg = any(TAXONOMY[c]["polarity"] == "negative" for c in codes)
    pos = any(TAXONOMY[c]["polarity"] == "positive" for c in codes)
    return "mixed" if neg and pos else "negative" if neg else "positive" if pos else "neutral"


def owning_team(codes: list[str]) -> str:
    from .data import TEAM_ORDER

    teams = {TAXONOMY[c]["team"] for c in codes if TAXONOMY[c].get("team")}
    for t in TEAM_ORDER:
        if t in teams:
            return t
    return "customer_care"
