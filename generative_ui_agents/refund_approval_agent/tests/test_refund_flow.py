"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation
accepted every message, including the templated queue list."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM, LLMError  # noqa: E402
from agent import RefundApprovalAgent  # noqa: E402
from a2ui_kit.server import create_app  # noqa: E402
from policy import evaluate  # noqa: E402
from store import INBOX, ORDERS  # noqa: E402
from triage import llm_triage, rule_triage  # noqa: E402


class Client:
    def __init__(self, sid):
        self.c = TestClient(create_app(RefundApprovalAgent(), HERE / "static"))
        self.sid, self.surface = sid, None

    def say(self, text):
        return self._post({"message": text})

    def press(self, name, **context):
        return self._post({"action": {"version": "1.0", "action": {
            "name": name, "surfaceId": self.surface, "sourceComponentId": name,
            "timestamp": "2026-12-27T10:00:00Z", "context": context}}})

    def _post(self, body):
        r = self.c.post("/api/turn", json={"sessionId": self.sid, **body})
        assert r.status_code == 200, r.text
        data = r.json()
        for m in data["messages"]:
            if "createSurface" in m:
                self.surface = m["createSurface"]["surfaceId"]
                self.created = m["createSurface"]
        return data


def test_triage_rules_on_inbox():
    got = {t.ticket_id: rule_triage(t.message) for t in INBOX}
    assert (got["TCK-9101"].issue, got["TCK-9101"].affected_pieces, got["TCK-9101"].wants) == ("damaged", 3, "either")
    assert got["TCK-9102"].issue == "not_delivered"
    assert got["TCK-9103"].issue == "quality"
    assert (got["TCK-9104"].issue, got["TCK-9104"].affected_pieces) == ("damaged", 1)  # "one of the four chairs"
    assert got["TCK-9105"].issue == "wrong_item"


def test_policy_recommendations():
    assert evaluate(ORDERS["OD-58190"], "not_delivered").resolution == "full_refund"
    late = evaluate(ORDERS["OD-57944"], "quality")
    assert late.resolution == "reject" and late.failed[0].name == "Return window"
    risky = evaluate(ORDERS["OD-58301"], "wrong_item")
    assert risky.risk_flag and risky.resolution == "replacement"
    assert evaluate(ORDERS["OD-58260"], "damaged", 4750).amount == 4750


def test_queue_is_a_templated_list():
    c = Client("q")
    c.say("show the queue")
    comps = {x["id"]: x for x in c.created["components"]}
    assert comps["list"]["children"] == {"path": "/tickets", "componentId": "item"}
    assert comps["item_btn"]["action"]["event"]["context"] == {"ticket_id": {"@path": "ticket_id"}}
    assert len(c.created["dataModel"]["tickets"]) == 5


def test_approve_partial_refund_with_audit():
    c = Client("a")
    c.say("show the queue")
    c.press("review_ticket", ticket_id="TCK-9101")
    decision = c.created["dataModel"]["decision"]
    assert decision["resolution"] == ["partial_refund"] and decision["amount"] == 875
    data = c.press("approve", decision=decision)
    assert "₹875" in data["reply"]
    audit = {r["field"]: r["value"] for r in c.created["dataModel"]["audit"]}
    assert audit["Changed recommendation"] == "No"
    assert "₹875" in c.created["dataModel"]["reply"]
    c.press("show_queue")
    assert len(c.created["dataModel"]["tickets"]) == 4


def test_override_needs_note_and_limit_forces_escalation():
    c = Client("b")
    c.say("show the queue")
    c.press("review_ticket", ticket_id="TCK-9104")
    d = dict(c.created["dataModel"]["decision"])
    assert d["amount"] == 4750  # one chair of four
    surface = c.surface

    # The customer wants the whole set back: over the approver's limit.
    d.update(resolution=["full_refund"], amount=18999, note="Customer won't reorder; whole set")
    data = c.press("approve", decision=d)
    assert "above your ₹10,000 limit" in data["reply"] and data["messages"] == []
    assert c.surface == surface  # card stays for editing

    # Changing the recommendation without a note is refused.
    d.update(amount=6000, resolution=["partial_refund"], note="")
    assert "internal note" in c.press("approve", decision=d)["reply"]

    d.update(resolution=["full_refund"], amount=18999, note="Customer won't reorder; whole set")
    data = c.press("escalate", decision=d)
    assert "finance" in data["reply"]
    audit = {r["field"]: r["value"] for r in c.created["dataModel"]["audit"]}
    assert audit["Changed recommendation"] == "Yes" and audit["Decided by"] == "Pending: finance"
    assert "finance team is reviewing a refund of ₹18,999" in c.created["dataModel"]["reply"]


def test_server_rechecks_amount_above_order_total():
    c = Client("c")
    c.say("show the queue")
    c.press("review_ticket", ticket_id="TCK-9102")
    d = dict(c.created["dataModel"]["decision"], amount=999999, note="testing the server check")
    assert "can't exceed the order total" in c.press("approve", decision=d)["reply"]


def test_pasted_message_creates_ticket_and_stale_card_is_refused():
    c = Client("d")
    c.say("show the queue")
    old = c.surface
    data = c.say("The cushion covers from OD-58277 are a different colour from the website. Replacement please.")
    assert "replacement" in data["reply"]
    c.surface = old
    assert "out of date" in c.press("review_ticket", ticket_id="TCK-9101")["reply"]
    assert "can't find order" in Client("e").say("Refund for OD-11111 please")["reply"]


class FakeLLM(LLM):
    def __init__(self, reply):
        super().__init__(provider="fake", model="scripted")
        self.reply = reply

    @property
    def is_mock(self):
        return False

    def complete_json(self, system, user, schema):
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_llm_triage_keeps_promises_out_of_model_text():
    t = llm_triage(FakeLLM({"order_id": "od-58213", "issue": "damaged", "affected_pieces": 3, "wants": "either",
                            "empathy": "Sorry! We'll refund ₹5,000 today."}), "cracked plates in OD-58213")
    assert t.order_id == "OD-58213" and t.affected_pieces == 3
    assert "₹" not in t.empathy  # replaced by the rule-based sentence


def test_llm_failure_falls_back():
    from a2ui_kit.server import Session
    agent, s = RefundApprovalAgent(), Session(id="f")
    turn = agent.handle(s, FakeLLM(LLMError("timeout")), "OD-58213 plates cracked", None, None)
    assert any("used rules instead" in n for n in turn.notes)
    assert s.validator.check(turn.messages) == []


def test_scenario_eval_dev_set_and_heldout_floor():
    import eval_triage as ev
    from a2ui_kit import evals
    dev = evals.run(evals.load(ev.HERE / "eval" / "cases.jsonl"), ev.rules)
    assert dev["passed"] == dev["n"], dev["misses"]
    test = evals.run(evals.load(ev.HERE / "eval" / "test.jsonl"), ev.rules)
    assert test["unreviewed"] <= 1 and test["passed"] >= 7  # frozen set; see the README


def test_unclear_messages_are_sent_to_a_person():
    from triage import rule_triage
    assert rule_triage("Can you check my order? Not sure what to do.").review  # no order, no issue
    assert rule_triage("OD-58213 arrived broken and it's the wrong colour").review  # two issues
    assert not rule_triage("Two plates from OD-58213 arrived cracked").review
