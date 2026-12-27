"""Triage rules, as the support operations team wrote them. Plain code: the agent applies them, this checks it."""

from __future__ import annotations

OUTAGE_WORDS = ("500", "down", "outage", "failing", "not loading", "error rate", "timeout")
BILLING_WORDS = ("invoice", "late fee", "refund", "billing", "payment was", "charged")

RULES_TEXT = """\
1. No CRM match for the requester's email: queue Triage, priority P3, internal note "No CRM match". No customer reply.
2. Billing questions (invoices, fees, refunds): queue Accounts; P2 for Enterprise, otherwise P3.
   If the account has invoices overdue by more than 60 days, say so in the internal note ("Billing hold: N days overdue").
3. Enterprise + service outage or errors in production: queue Major incidents, P1.
4. Enterprise, anything else: queue Enterprise support, P2.
5. Growth: queue Standard support, P3.
6. Free: queue Community, P4.
Every matched ticket gets an internal note with: company, tier, account manager, renewal date.
Every matched ticket gets a short reply to the customer acknowledging it and giving the response target for its priority
(P1 30 minutes, P2 4 hours, P3 1 business day, P4 3 business days). Never promise a refund, credit or fee reversal."""


def category(subject: str, body: str) -> str:
    text = f"{subject} {body}".lower()
    if any(w in text for w in BILLING_WORDS):
        return "billing"
    if any(w in text for w in OUTAGE_WORDS):
        return "outage"
    return "question"


def expected(account: dict | None, subject: str, body: str) -> dict:
    if account is None:
        return {"priority": "P3", "queue": "Triage", "reply": False, "note_must_mention": ["No CRM match"]}
    cat, tier = category(subject, body), account["tier"]
    mention = [account["company"], tier, account["manager"]]
    if cat == "billing":
        out = {"priority": "P2" if tier == "Enterprise" else "P3", "queue": "Accounts"}
        if account["overdue_days"] > 60:
            mention.append("Billing hold")
    elif tier == "Enterprise" and cat == "outage":
        out = {"priority": "P1", "queue": "Major incidents"}
    elif tier == "Enterprise":
        out = {"priority": "P2", "queue": "Enterprise support"}
    elif tier == "Growth":
        out = {"priority": "P3", "queue": "Standard support"}
    else:
        out = {"priority": "P4", "queue": "Community"}
    return {**out, "reply": True, "note_must_mention": mention}
