"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation
accepted every message, including the two VegaChart specs and the sliders."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM, LLMError  # noqa: E402
from a2ui_kit.server import Session, create_app  # noqa: E402
from agent import MediaMixPlannerAgent  # noqa: E402
from intake import llm_brief, rule_brief  # noqa: E402
from mix import CHANNELS, check, optimise, result, totals  # noqa: E402

BRIEF = ("Plan ₹50 lakh for the Diwali launch of our millet snack in South India. Goal is trial among 25 to 40 "
         "year olds, 6 weeks.")
EVEN = {c.id: 17 for c in CHANNELS} | {"ooh": 16, "influencer": 16}


class Client:
    def __init__(self, sid):
        self.c = TestClient(create_app(MediaMixPlannerAgent(), HERE / "static"))
        self.sid, self.surface, self.data = sid, None, None

    def say(self, text):
        return self._post({"message": text})

    def press(self, name, **context):
        return self._post({"action": {"version": "1.0", "action": {
            "name": name, "surfaceId": self.surface, "sourceComponentId": name,
            "timestamp": "2026-12-29T10:00:00Z", "context": context}}})

    def _post(self, body):
        r = self.c.post("/api/turn", json={"sessionId": self.sid, **body})
        assert r.status_code == 200, r.text
        out = r.json()
        for m in out["messages"]:
            if "createSurface" in m:
                self.surface, self.data = m["createSurface"]["surfaceId"], m["createSurface"]["dataModel"]
            if "updateDataModel" in m:
                self.data = m["updateDataModel"]["value"]
        return out


def test_brief_reader():
    b = rule_brief(BRIEF)
    assert (b.budget, b.goal, b.weeks, b.product) == (5e6, "trial", 6, "millet snack")
    assert rule_brief("We have 1.2 crore for brand awareness").budget == 1.2e7
    assert rule_brief("1.2 crore for brand awareness").goal == "reach"


def test_diminishing_returns_and_optimiser_beats_even_split():
    c = CHANNELS[0]
    assert result(c, 2e5, "trial") - result(c, 1e5, "trial") < result(c, 1e5, "trial") - result(c, 0, "trial")
    best = optimise(5e6, "trial")
    assert abs(sum(best.values()) - 5e6) < 1 and not [m for k, m in check(5e6, best) if k == "block"]
    even = {c.id: 5e6 / len(CHANNELS) for c in CHANNELS}
    assert totals(best)["trial"] > totals(even)["trial"]


def test_goal_changes_the_split():
    trial, reach = optimise(5e6, "trial"), optimise(5e6, "reach")
    assert reach["video"] > trial["video"] and trial["qcom"] > reach["qcom"]


def test_plan_surface_and_compare():
    c = Client("p")
    out = c.say(BRIEF)
    assert "first purchases" in out["reply"] and c.data["bar"]["spec"]["data"]["values"]
    out = c.press("compare", mine=EVEN)
    assert "fewer first purchases" in out["reply"] and "above its 15% maximum" in out["reply"]
    plans = {r["plan"] for r in c.data["bar"]["spec"]["data"]["values"]}
    assert plans == {"Optimised", "Your split"}


def test_submit_blocks_and_reviews():
    c = Client("s")
    c.say(BRIEF)
    assert "Fix these first" in c.press("submit", mine=EVEN)["reply"]
    out = c.press("submit", mine={"video": 30, "social": 30, "search": 10, "qcom": 20, "ooh": 0, "influencer": 10})
    assert "Brand safety" in out["reply"] and "CMO" in out["reply"] and c.data["status"] == "Submitted (demo)"


def test_switching_goal_in_words():
    c = Client("g")
    c.say(BRIEF)
    c.say("Optimise for reach instead")
    assert c.data["kpi"]["goal"] == "People reached"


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


def test_llm_brief_budget_must_be_in_the_text():
    b = llm_brief(FakeLLM({"budget_text": "80 lakh", "goal": "trial", "weeks": 6, "product": "millet snack"}), BRIEF)
    assert b.budget is None and "budget" in b.dropped and b.weeks == 6
    b = llm_brief(FakeLLM({"budget_text": "₹50 lakh", "goal": "trial", "weeks": 6, "product": "millet snack"}), BRIEF)
    assert b.budget == 5e6


def test_llm_failure_falls_back():
    agent, s = MediaMixPlannerAgent(), Session(id="f")
    turn = agent.handle(s, FakeLLM(LLMError("timeout")), BRIEF, None, None)
    assert any("rules instead" in n for n in turn.notes) and s.validator.check(turn.messages) == []
