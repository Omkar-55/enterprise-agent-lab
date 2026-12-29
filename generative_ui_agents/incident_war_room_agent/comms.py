"""Status page drafts.

Code writes everything a customer could hold you to: the status, which
features are affected, and when the next update comes. The model writes one
plain sentence about impact, and that sentence is thrown out if it promises a
fix time, names a cause before the cause is confirmed, or quotes a number.
"""

from __future__ import annotations

import re

from a2ui_kit.llm import LLM, LLMError

FEATURES = {"payments-gateway": "card payments", "checkout-api": "checkout", "mobile-app": "ordering in the app",
            "search-api": "product search", "inventory-sync": "stock levels"}
STAGES = ["Investigating", "Identified", "Monitoring", "Resolved"]
NEXT_UPDATE = {"SEV1": 15, "SEV2": 30, "SEV3": 60, "SEV4": 60}

SCHEMA = {"type": "object", "properties": {"impact": {"type": "string"}}, "required": ["impact"],
          "additionalProperties": False}

_BLOCK = [
    re.compile(r"\b\d"),  # any number: rates, times, counts
    re.compile(r"\b(will be|should be|expect|eta|within|by (today|tonight|tomorrow)|shortly|soon)\b", re.I),
    re.compile(r"\b(deploy|release|bug|rollback|roll back|engineer|vendor|provider|network)\b", re.I),
    re.compile(r"\b(guarantee|compensat|refund)\w*", re.I),
]


def features(services: list[str]) -> list[str]:
    return [FEATURES[s] for s in services if s in FEATURES]


def rule_impact(services: list[str], stage: str) -> str:
    f = features(services)
    joined = ", ".join(f[:-1]) + f" and {f[-1]}" if len(f) > 1 else (f[0] if f else "some features")
    if stage == "Resolved":
        return f"{joined.capitalize()} {'are' if len(f) > 1 else 'is'} working normally again."
    if stage == "Monitoring":
        return f"{joined.capitalize()} {'are' if len(f) > 1 else 'is'} recovering."
    return f"Some customers can't complete {joined}."


def safe_impact(sentence: str) -> bool:
    s = sentence.strip()
    return 0 < len(s) <= 180 and s.count(".") <= 1 and not any(p.search(s) for p in _BLOCK)


def llm_impact(llm: LLM, services: list[str], stage: str, severity: str) -> tuple[str, str]:
    """Returns (sentence, source). Falls back to the rule sentence if the model's is unsafe."""
    system = ("Write ONE short sentence for a public status page describing what customers can't do right now. "
              "Plain words. No numbers, no times, no causes, no promises, no apology. "
              f"Affected features: {', '.join(features(services))}. Stage: {stage}. Severity: {severity}.")
    try:
        out = llm.complete_json(system, "Write the impact sentence.", SCHEMA)
    except LLMError:
        return rule_impact(services, stage), "rules (model call failed)"
    sentence = str(out.get("impact", "")).strip()
    if safe_impact(sentence):
        return sentence, "model"
    return rule_impact(services, stage), "rules (model sentence failed the filter)"


def draft(stage: str, services: list[str], severity: str, impact: str) -> str:
    title = {"Investigating": "We're looking into a problem", "Identified": "We've found the problem",
             "Monitoring": "A fix is in place", "Resolved": "This is resolved"}[stage]
    lines = [f"{stage}: {title}", impact]
    if stage == "Identified":
        lines.append("We've identified the cause and are working on a fix.")
    if stage != "Resolved":
        lines.append(f"Next update in {NEXT_UPDATE[severity]} minutes.")
    return "\n".join(lines)
