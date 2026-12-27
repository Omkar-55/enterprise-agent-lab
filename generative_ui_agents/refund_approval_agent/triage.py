"""Read a customer's message: which order, what went wrong, how many pieces.

The model's job is reading and tone. It returns an issue category, the number
of affected pieces, what the customer asked for, and one empathetic sentence.
Amounts, eligibility and promises come from `policy.py`, so the drafted reply
can't commit to something the policy doesn't allow.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from a2ui_kit.llm import LLM

from policy import ISSUES

WORD_NUMS = {"one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}


@dataclass
class Triage:
    order_id: str
    issue: str
    affected_pieces: int  # 0 = whole order / not applicable
    wants: str  # refund | replacement | either
    empathy: str
    source: str = "rules"


def rule_triage(message: str) -> Triage:
    t = message.lower()
    m = re.search(r"\b(OD-\d{5})\b", message, re.I)
    order_id = m.group(1).upper() if m else ""
    if re.search(r"\b(lost|not (been )?delivered|never arrived|still (shows )?in transit)\b", t):
        issue = "not_delivered"
    elif re.search(r"\b(crack\w*|broken|damaged|shattered|dent\w*|torn|wobbl\w*)\b", t):
        issue = "damaged"
    elif re.search(r"\b(wrong|different (colou?r|size|item|product)|not what i ordered)\b", t):
        issue = "wrong_item"
    elif re.search(r"\b(thinner|quality|not as (shown|described)|cheap|faded)\b", t):
        issue = "quality"
    elif re.search(r"\b(don'?t (need|want)|changed my mind|no longer)\b", t):
        issue = "changed_mind"
    else:
        issue = "other"

    pieces = 0
    if issue == "damaged":
        nouns = r"(plates?|bowls?|cups?|chairs?|pieces?|glasses?|mugs?)"
        # "one of the four chairs" means one chair, not four.
        for num in re.findall(rf"\b(\d+|one|two|three|four|five|six) of (?:the|my) (?:\w+ )?{nouns}", t):
            pieces += int(num[0]) if num[0].isdigit() else WORD_NUMS[num[0]]
        t_counts = re.sub(rf"\b(\d+|one|two|three|four|five|six) of (?:the|my) (?:\w+ )?{nouns}", " ", t)
        for num, _ in re.findall(r"\b(\d+|one|two|three|four|five|six|a|an)\s+(plates?|bowls?|cups?|chairs?|pieces?|glasses?|mugs?)\b", t_counts):
            pieces += int(num) if num.isdigit() else WORD_NUMS[num]

    wants = ("either" if re.search(r"\bor (a )?replacement|whichever\b", t)
             else "replacement" if "replace" in t else "refund")
    empathy = {
        "damaged": "I'm sorry your order arrived damaged; that's not the experience we want for you.",
        "not_delivered": "I'm sorry your parcel hasn't reached you, especially when it was meant as a gift."
        if "gift" in t else "I'm sorry your parcel hasn't reached you.",
        "wrong_item": "I'm sorry we sent the wrong item.",
        "quality": "Thanks for telling us the product didn't match what you expected.",
        "changed_mind": "Thanks for letting us know.",
        "other": "Thanks for reaching out about your order.",
    }[issue]
    return Triage(order_id, issue, pieces, wants, empathy)


TRIAGE_SCHEMA = {
    "type": "object",
    "properties": {
        "order_id": {"type": "string", "description": "Order id like OD-12345, or empty if none is given."},
        "issue": {"type": "string", "enum": list(ISSUES)},
        "affected_pieces": {"type": "integer", "description": "Damaged or wrong pieces mentioned; 0 if not stated."},
        "wants": {"type": "string", "enum": ["refund", "replacement", "either"]},
        "empathy": {"type": "string", "description": "One warm sentence to the customer. No amounts, dates or promises."},
    },
    "required": ["order_id", "issue", "affected_pieces", "wants", "empathy"],
    "additionalProperties": False,
}


def llm_triage(llm: LLM, message: str) -> Triage:
    system = (
        "You read customer support messages for an Indian home and lifestyle retailer and classify them. "
        "Extract only what the message says. The empathy sentence must not mention money, timelines or outcomes, "
        "because a policy engine decides those."
    )
    raw = llm.complete_json(system, message, TRIAGE_SCHEMA)
    rules = rule_triage(message)
    order_id = str(raw.get("order_id", "")).upper()
    empathy = str(raw.get("empathy", "")).strip()
    if re.search(r"[₹\d]|refund|replace|days?\b", empathy, re.I) or not empathy:
        empathy = rules.empathy  # keep commitments out of model-written text
    return Triage(
        order_id=order_id if re.fullmatch(r"OD-\d{5}", order_id) else rules.order_id,
        issue=raw.get("issue") if raw.get("issue") in ISSUES else rules.issue,
        affected_pieces=max(0, min(int(raw.get("affected_pieces") or 0), 50)),
        wants=raw.get("wants") if raw.get("wants") in {"refund", "replacement", "either"} else rules.wants,
        empathy=empathy[:240],
        source="llm",
    )
