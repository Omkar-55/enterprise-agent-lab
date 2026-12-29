"""The audit summary of a certified review: written by a model if one is set, checked against the facts.

Every number in the model's text must be one of the review's own figures and
every person it names must be in the review; otherwise the rule-written
summary is used. Auditors read this, so a wrong number is worse than a plain one.
"""

from __future__ import annotations

import re

from a2ui_kit.llm import LLM, LLMError

from review import CAMPAIGN, DUE, REVIEWER, TODAY, User, ent_label


def facts(us: list[User]) -> dict:
    grants = [(u, g) for u in us for g in u.grants]
    return {
        "campaign": CAMPAIGN, "reviewer": REVIEWER, "certified_on": TODAY.strftime("%d %b %Y"),
        "due": DUE.strftime("%d %b %Y"), "people": len(us), "items": len(grants),
        "kept": sum(g.decision == "keep" for _, g in grants),
        "revoked": sum(g.decision == "revoke" for _, g in grants),
        "leavers": [u.name for u in us if u.status == "left"],
        "movers": [u.name for u in us if u.status == "moved"],
        "controls": [{"person": u.name, "access": ent_label(g.ent), "control": g.control}
                     for u, g in grants if g.decision == "keep_control"],
        "dormant_revoked": sum(g.decision == "revoke" and (g.last_used is None or (TODAY - g.last_used).days > 90)
                               for _, g in grants),
    }


def rule_summary(f: dict) -> str:
    lines = [f"{f['reviewer']} certified the {f['campaign']} on {f['certified_on']}, ahead of the {f['due']} deadline. "
             f"{f['people']} people and {f['items']} access items were reviewed: {f['kept']} kept, {f['revoked']} "
             f"revoked, and {len(f['controls'])} kept with a compensating control."]
    if f["leavers"]:
        lines.append("All access for leavers was revoked (" + ", ".join(f["leavers"]) + ").")
    if f["movers"]:
        lines.append("Access left over from a previous team was revoked for " + ", ".join(f["movers"]) + ".")
    lines.append(f"{f['dormant_revoked']} items unused for more than 90 days, or never used, were revoked.")
    for c in f["controls"]:
        lines.append(f"{c['person']} keeps {c['access']} under this control: {c['control']}.")
    return " ".join(lines)


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?", text))


def llm_summary(llm: LLM, f: dict) -> tuple[str, str]:
    """(summary, source). Falls back to the rule summary if the model's text doesn't check out."""
    fallback = rule_summary(f)
    try:
        raw = llm.complete_json(
            "Write a short, factual audit summary (4 to 6 sentences) of a user access review from these facts. Use "
            "only the facts given; no numbers or names that aren't in them.",
            str(f), {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"],
                     "additionalProperties": False})
    except LLMError:
        return fallback, "rules (model failed)"
    text = str(raw.get("summary") or "").strip()
    allowed = _numbers(str(f))
    names = {n for c in f["controls"] for n in [c["person"]]} | set(f["leavers"]) | set(f["movers"]) | {f["reviewer"]}
    stray = _numbers(text) - allowed
    caps = set(re.findall(r"\b[A-Z][a-z]+ [A-Z][a-z]+\b", text))
    unknown = {c for c in caps if c not in names and c not in f["campaign"] and not c.startswith(("Payment ", "Vendor "))}
    if not text or stray or unknown:
        return fallback, "rules (model text didn't match the facts)"
    return text, "model"
