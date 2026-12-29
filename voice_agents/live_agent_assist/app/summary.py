"""After-call work: summary, wrap-up code and what still needs doing. Template by default; LLM if configured."""

from __future__ import annotations

import json

from .engine import PLAYBOOK, AssistState

WRAP = {"move_home": "MOVE-HOME", "payment_difficulty": "PAY-PLAN", "bill_dispute": "BILL-QUERY",
        "outage": "OUTAGE", "new_connection": "SALES-NEW"}


def wrap_up(s: AssistState) -> dict:
    primary = s.intents[0] if s.intents else None
    missed = [PLAYBOOK["disclosures"][d]["label"] for d, done in s.required.items() if not done]
    todo = []
    if s.complaint == "open":
        todo.append("Log the complaint (not logged on the call)")
    if any(f in s.flags for f in ("medical_equipment", "age_or_health")):
        todo.append("Priority services register: record whether the customer consented")
    if "bereavement" in s.flags:
        todo.append("Start the bereavement process and hold collections for 30 days")
    todo += [f"Follow up: {m}" for m in missed]
    return {"wrap_code": WRAP.get(primary, "GENERAL"), "intents": s.intents, "fields": s.fields, "vulnerability": s.flags,
            "complaint": s.complaint, "disclosures_missed": missed, "escalated": s.escalated, "follow_ups": todo,
            "avg_sentiment": round(sum(s.sentiment) / len(s.sentiment), 2) if s.sentiment else 0.0}


def template_summary(s: AssistState) -> str:
    w = wrap_up(s)
    needs = ", ".join(PLAYBOOK["intents"][i]["label"].lower() for i in s.intents) or "general enquiry"
    facts = "; ".join(f"{k.replace('_', ' ')} {v}" for k, v in s.fields.items())
    parts = [f"Customer called about: {needs}."]
    if facts:
        parts.append(f"Captured: {facts}.")
    if s.flags:
        parts.append("Vulnerability noted: " + ", ".join(PLAYBOOK["vulnerability"][f]["label"].lower() for f in s.flags) + ".")
    if s.complaint:
        parts.append("Complaint " + ("logged on the call." if s.complaint == "logged" else "raised but not logged."))
    if w["disclosures_missed"]:
        parts.append("Not covered on the call: " + "; ".join(d.lower() for d in w["disclosures_missed"]) + ".")
    return " ".join(parts)


def llm_summary(s: AssistState, client, model: str, extra_body: dict | None = None) -> str:
    """Summary from the masked transcript. Facts the engine captured are given so the model doesn't invent them."""
    lines = "\n".join(f"{x['speaker'].upper()}: {x['text']}" for x in s.transcript)
    msg = client.chat.completions.create(
        model=model, temperature=0.1, max_tokens=220, extra_body=extra_body or None,
        messages=[{"role": "system", "content": "Write a call summary for the customer record in 3 to 5 plain sentences: "
                   "why they called, what was agreed, what is still open. Use only facts in the transcript. "
                   "Never include card numbers."},
                  {"role": "user", "content": f"Captured fields: {json.dumps(s.fields)}\n\nTranscript:\n{lines}"}],
    ).choices[0].message
    return (msg.content or "").strip()
