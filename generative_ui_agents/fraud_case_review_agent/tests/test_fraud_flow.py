"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation
accepted every message, including the queue update after each decision."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM, LLMError  # noqa: E402
from a2ui_kit.server import create_app  # noqa: E402
from agent import FraudCaseReviewAgent  # noqa: E402
from fraud import ALERTS, band, decide_rules, mule_pattern, recommend, score  # noqa: E402
from narrative import grounded, narrative, rule_narrative  # noqa: E402

BY = {a.id: a for a in ALERTS}


class Client:
    def __init__(self, sid):
        self.c = TestClient(create_app(FraudCaseReviewAgent(), HERE / "static"))
        self.sid, self.surfaces, self.data = sid, {}, {}

    def say(self, text):
        return self._post({"message": text})

    def press(self, prefix, name, **context):
        return self._post({"action": {"version": "1.0", "action": {
            "name": name, "surfaceId": self.surfaces[prefix], "sourceComponentId": name,
            "timestamp": "2026-12-29T10:00:00Z", "context": context}}})

    def _post(self, body):
        r = self.c.post("/api/turn", json={"sessionId": self.sid, **body})
        assert r.status_code == 200, r.text
        out = r.json()
        for m in out["messages"]:
            if "createSurface" in m:
                sid = m["createSurface"]["surfaceId"]
                self.surfaces[sid.split("-")[0]] = sid
                self.data[sid] = m["createSurface"]["dataModel"]
            if "updateDataModel" in m:
                self.data[m["updateDataModel"]["surfaceId"]] = m["updateDataModel"]["value"]
        return out

    def decide(self, **d):
        base = {"action": [], "reason": [], "note": "", "reviewer": ""}
        return self.press("case", "decide", decision=base | d)


def test_scorecard_and_recommendations():
    assert {a.id: recommend(a) for a in ALERTS} == {
        "FA-7101": "block", "FA-7102": "release", "FA-7103": "sar", "FA-7104": "release", "FA-7105": "block"}
    s, fired = score(BY["FA-7104"])
    assert s == 0 and any(p < 0 for _, p in fired)  # customer confirmed on a recorded call
    assert mule_pattern(BY["FA-7103"]) and band(score(BY["FA-7101"])[0]) == "High"


def test_decision_rules():
    hi = BY["FA-7101"]
    assert any("four-eyes" in p for p in decide_rules(hi, "release", "", "Customer called back to confirm", ""))
    assert decide_rules(hi, "release", "", "Customer called back to confirm", "P. Nair") == []
    assert any("reason" in p for p in decide_rules(hi, "block", "", "", ""))
    assert any("pattern" in p for p in decide_rules(BY["FA-7102"], "sar", "", "x" * 20, ""))


def test_queue_review_block_updates_queue():
    c = Client("q")
    c.say("show the alert queue")
    assert c.data[c.surfaces["queue"]]["items"][0]["alert"] in ("FA-7101", "FA-7105")
    c.press("queue", "review", alert="FA-7101")
    assert c.data[c.surfaces["case"]]["kpi"]["rec"] == "Block card or account"
    assert "Not yet" in c.decide(action=["block"])["reply"]
    out = c.decide(action=["block"], reason=["Account takeover"])
    assert any("deleteSurface" in m for m in out["messages"])
    item = next(i for i in c.data[c.surfaces["queue"]]["items"] if i["alert"] == "FA-7101")
    assert item["status"] == "Decided: Block card or account"
    assert c.data[c.surfaces["queue"]]["kpi"]["open"] == "4"


def test_mule_case_opens_a_report_draft():
    c = Client("s")
    c.say("show the alert queue")
    c.press("queue", "review", alert="FA-7103")
    out = c.decide(action=["sar"])
    sar = c.data[c.surfaces["sar"]]
    assert "nothing is filed" in out["reply"] and "Vertex Traders" in sar["narrative"]
    assert "₹1,32,000" in sar["narrative"]


def test_already_decided_case_cannot_be_reopened():
    c = Client("r")
    c.say("show the alert queue")
    c.press("queue", "review", alert="FA-7102")
    c.decide(action=["release"])
    assert "already decided" in c.press("queue", "review", alert="FA-7102")["reply"]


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


def test_narrative_numbers_must_come_from_the_case():
    a = BY["FA-7103"]
    assert grounded(rule_narrative(a), a)
    good = ("Vertex Traders received 14 credits under ₹10,000 from 14 different senders and sent ₹1,32,000 to a new "
            "beneficiary at 12:15.")
    assert narrative(FakeLLM({"narrative": good}), a)[1].startswith("model")
    bad = "Vertex Traders moved about ₹5,00,000 through 30 accounts."
    text, src = narrative(FakeLLM({"narrative": bad}), a)
    assert src.startswith("rules") and "5,00,000" not in text
    assert "failed" in narrative(FakeLLM(LLMError("timeout")), a)[1]


def test_scenario_eval_dev_set_and_heldout_floor():
    import eval_scorecard as ev
    from a2ui_kit import evals
    dev = evals.run(evals.load(ev.HERE / "eval" / "cases.jsonl"), ev.predict)
    assert dev["passed"] == dev["n"], dev["misses"]
    test = evals.run(evals.load(ev.HERE / "eval" / "test.jsonl"), ev.predict)
    assert test["unreviewed"] == 0


def test_unsure_cases_need_a_second_analyst_to_release():
    from fraud import Alert, decide_rules, needs_second_look
    near = Alert("x", "x", 900, 3000, "Pune", "card", [], {"new_beneficiary": True, "pass_through": True})  # 35
    assert "close to a band line" in needs_second_look(near)
    assert any("second reviewer" in p for p in decide_rules(near, "release", "", "Spoke to the customer, fine", ""))
    odd = Alert("y", "y", 900, 3000, "Pune", "card", [], {"sim_swap": True})
    assert "doesn't know" in needs_second_look(odd)
