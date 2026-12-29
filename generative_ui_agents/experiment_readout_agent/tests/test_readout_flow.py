"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation accepted every message."""

import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM  # noqa: E402
from a2ui_kit.server import create_app  # noqa: E402
from agent import ExperimentReadoutAgent  # noqa: E402
from intake import llm_ask, rule_ask  # noqa: E402
from stats import EXPERIMENTS, Arm, decide, guardrail_checks, prop_diff, srm  # noqa: E402


class Client:
    def __init__(self, sid="t"):
        self.c = TestClient(create_app(ExperimentReadoutAgent(), HERE / "static"))
        self.sid, self.surface, self.data = sid, None, None

    def say(self, text):
        return self._post({"message": text})

    def press(self, name, **context):
        return self._post({"action": {"version": "1.0", "action": {
            "name": name, "surfaceId": self.surface, "sourceComponentId": name,
            "timestamp": "2026-12-30T10:00:00Z", "context": context}}, "dataModel": self.data})

    def _post(self, body):
        r = self.c.post("/api/turn", json={"sessionId": self.sid, **body})
        assert r.status_code == 200, r.text
        out = r.json()
        for m in out["messages"]:
            if "createSurface" in m:
                self.surface, self.data = m["createSurface"]["surfaceId"], m["createSurface"]["dataModel"]
        return out


def test_statistics_match_hand_calculations():
    e = EXPERIMENTS["checkout"]
    c = prop_diff(e.a, e.b)
    # pa = 2895/40210, pb = 3168/40118; unpooled SE for the interval, pooled SE for the test
    se = math.sqrt(0.0720 * 0.9280 / 40210 + 0.07897 * 0.92103 / 40118)
    assert abs(c["diff"] - 0.006966) < 1e-5 and abs((c["hi"] - c["lo"]) / 2 - 1.96 * se) < 2e-5
    assert c["p"] < 0.001
    x2, p = srm(e)
    assert abs(x2 - 0.105) < 0.01 and p > 0.7  # 40,210 vs 40,118 is fine for a 50/50 split
    assert srm(EXPERIMENTS["pricing"])[1] < 0.001  # 16,420 vs 14,980 is not


def test_decision_rules():
    assert decide(EXPERIMENTS["pricing"])["decision"] == "Don't trust this result"
    assert decide(EXPERIMENTS["recs"])["decision"] == "Keep running"  # day 4 of 14, p = 0.02 is peeking
    d = decide(EXPERIMENTS["checkout"])
    assert d["decision"] == "Ship B with a watch" and "Page load p95" in d["why"]
    states = {g["name"]: g["state"] for g in guardrail_checks(EXPERIMENTS["checkout"])}
    assert states == {"Page load p95": "unclear", "Refund rate": "ok", "Support contacts": "ok"}


def test_a_harmed_guardrail_stops_the_test_even_when_conversion_wins():
    e = EXPERIMENTS["checkout"]
    worse = Arm(e.b.users, e.b.conversions, e.b.revenue_mean, e.b.revenue_sd,
                {**e.b.guard, "Refund rate": e.a.guard["Refund rate"] + 1.5})
    bad = type(e)(**{**e.__dict__, "b": worse})
    assert decide(bad)["decision"] == "Stop the test" and "Refund rate" in decide(bad)["why"]


def test_reading_questions():
    assert (rule_ask("Read out the checkout test").experiment, rule_ask("Read out the checkout test").intent) == ("checkout", "readout")
    assert rule_ask("Can we ship the 'buy it again' row now?").intent == "stop_now"
    assert rule_ask("Is it better on mobile?").intent == "segments"
    assert rule_ask("Which experiments do you have?").intent == "list"

    class Fake(LLM):
        def __init__(self):
            super().__init__(provider="fake", model="scripted")

        def complete_json(self, system, user, schema, **kw):
            return {"experiment": "loyalty", "intent": "readout"}

    assert llm_ask(Fake(), "how did loyalty do").experiment == ""  # not one of ours


def test_full_session():
    c = Client()
    assert c.say("hello")["reply"].startswith("Experiments I can read out")
    out = c.say("Read out the checkout test")
    assert out["reply"].startswith("**One-page checkout: Ship B with a watch.**")
    assert c.data["kpi"]["conv"] == "7.20% → 7.90%" and c.data["guards"][0]["state"] == "Can't rule out harm"
    assert "draft for the product review; not sent" in c.data["readout"] and len(c.data["segments"]) == 4
    assert c.data["chart"]["data"]["values"][0]["slice"] == "All users"
    assert "isn't peeking" in c.say("can we stop the checkout test now")["reply"]
    assert "clues, not results" in c.say("Is it better on mobile?")["reply"]
    held = c.say("Show the checkout test for enterprise accounts")["reply"]  # a filter it doesn't have
    assert held.startswith("I haven't answered yet") and '"enterprise"' in held
    out = c.press("open", key="pricing")
    assert "Sample ratio mismatch" in out["reply"] and "mismatch" in c.data["checks"][0]["line"]
    assert c.say("Can we ship the 'buy it again' row now?")["reply"].startswith("I'd wait. It's day 4 of 14")
    old = c.surface
    c.say("Read out the checkout test")
    c.surface = old
    assert c.press("open", key="recs")["reply"] == "That readout is out of date."
