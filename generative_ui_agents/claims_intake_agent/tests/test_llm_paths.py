"""LLM paths with a scripted fake model (no network): plan filtering, and the
freeform validate -> repair -> fallback loop."""

import json
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]

from a2ui_kit.llm import LLM, LLMError  # noqa: E402
from a2ui_kit.server import Session  # noqa: E402
from agent import ClaimsIntakeAgent  # noqa: E402
from planner import llm_plan  # noqa: E402

TODAY = date(2026, 12, 27)


class FakeLLM(LLM):
    def __init__(self, replies):
        super().__init__(provider="fake", model="scripted")
        self.replies = list(replies)
        self.prompts = []

    @property
    def is_mock(self):
        return False

    def complete_json(self, system, user, schema):
        self.prompts.append(user)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def test_llm_plan_filters_hallucinations():
    fake = FakeLLM([{
        "claim_type": "motor",
        "extracted": [
            {"key": "incident_date", "value": "2026-12-26"},
            {"key": "incident_date", "value": "2027-02-01"},      # future -> dropped
            {"key": "injuries", "value": "maybe"},                 # not an option -> dropped
            {"key": "estimated_cost", "value": "₹ 42,000"},       # normalised
            {"key": "hospital_name", "value": "Not a motor field"},  # wrong claim type -> dropped
        ],
        "summary": "Looks like a motor claim.",
    }])
    plan = llm_plan(fake, "car accident, repair about ₹42,000", TODAY)
    assert plan.claim_type == "motor"
    assert plan.answers["incident_date"] == "2026-12-26"
    assert plan.answers["estimated_cost"] == "42000"
    fake = FakeLLM([{"claim_type": "motor", "extracted": [{"key": "estimated_cost", "value": "987654321"}],
                     "summary": "Your claim for ₹98,76,54,321 is approved."}])
    plan = llm_plan(fake, "car accident", TODAY)           # a cost the customer never gave, and a decision
    assert "estimated_cost" not in plan.answers and plan.summary == "Here's what I understood from your message."
    assert "injuries" not in plan.answers and "hospital_name" not in plan.answers


def _components(valid=True):
    comps = [
        {"id": "root", "component": "Column", "children": ["t", "f", "go"]},
        {"id": "t", "component": "Text", "text": "## Claim"},
        {"id": "f", "component": "TextField", "label": "Policy", "value": {"@path": "/claim/policy_number"}},
        {"id": "go", "component": "Button", "child": "gol",
         "action": {"event": {"name": "submit_details", "context": {"claim": {"@path": "/claim"}}}}},
        {"id": "gol", "component": "Text", "text": "Review"},
    ]
    if not valid:
        comps[1]["variant"] = "h1"  # not in the basic catalog enum
    return {"components_json": json.dumps(comps)}


def _plan_reply():
    return {"claim_type": "travel", "extracted": [{"key": "issue_type", "value": "baggage"}], "summary": "Travel claim."}


def test_freeform_repairs_once():
    agent = ClaimsIntakeAgent(today=TODAY)
    agent.ui_mode = "freeform"
    fake = FakeLLM([_plan_reply(), _components(valid=False), _components(valid=True)])
    turn = agent.handle(Session(id="x"), fake, "lost baggage", None, None)
    assert turn.ui_mode == "freeform"
    assert any("rejected" in n for n in turn.notes)
    assert any("accepted on attempt 2" in n for n in turn.notes)
    assert "rejected" in fake.prompts[-1]  # validator errors were fed back


def test_freeform_falls_back_to_compiled():
    agent = ClaimsIntakeAgent(today=TODAY)
    agent.ui_mode = "freeform"
    fake = FakeLLM([_plan_reply(), _components(valid=False), LLMError("timeout")])
    turn = agent.handle(Session(id="y"), fake, "lost baggage", None, None)
    assert turn.ui_mode == "compiled"
    assert "Fell back to the compiled form." in turn.notes


def test_planner_failure_uses_rules():
    agent = ClaimsIntakeAgent(today=TODAY)
    fake = FakeLLM([LLMError("401 unauthorised")])
    session = Session(id="z")
    turn = agent.handle(session, fake, "Someone rear-ended my car yesterday", None, None)
    assert any("used rules instead" in n for n in turn.notes)
    assert session.validator.check(turn.messages) == []
