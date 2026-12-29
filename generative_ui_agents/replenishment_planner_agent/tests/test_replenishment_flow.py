"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation
accepted every message, including the per-product decision cards."""

import copy
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM, LLMError  # noqa: E402
from a2ui_kit.server import Session, create_app  # noqa: E402
from agent import ReplenishmentPlannerAgent  # noqa: E402
from intake import llm_instruction, rule_instruction  # noqa: E402
from inventory import catalog, plan, spike  # noqa: E402


class Client:
    def __init__(self, sid):
        self.c = TestClient(create_app(ReplenishmentPlannerAgent(), HERE / "static"))
        self.sid, self.surfaces, self.data = sid, {}, {}

    def say(self, text):
        return self._post({"message": text})

    def press(self, name, **context):
        return self._post({"action": {"version": "1.0", "action": {
            "name": name, "surfaceId": self.surfaces["plan"], "sourceComponentId": name,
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

    def plan(self):
        return self.data[self.surfaces["plan"]]


def test_orders_respect_case_pack_minimum_shelf_life_and_space():
    cat = catalog()
    for sid, s in cat.items():
        p = plan(s, 95)
        if p.order:
            assert p.order % s.case_pack == 0
            assert p.order >= s.moq or any("caps" in f for f in p.flags)
            assert s.on_hand + s.on_order + p.order <= s.max_units
            if s.shelf_days:
                assert p.order <= p.demand * s.shelf_days - s.on_hand + s.case_pack


def test_flags():
    cat = catalog()
    assert spike(cat["GHEE1"])[0] and not spike(cat["ATTA5"])[0]
    assert any("Excess" in f for f in plan(cat["COFFEE"], 95).flags) and plan(cat["COFFEE"], 95).order == 0
    assert any("Stockout" in f for f in plan(cat["NOOD"], 95).flags)
    assert plan(cat["GHEE1"], 95, include_spike=True).order > plan(cat["GHEE1"], 95).order


def test_higher_service_level_costs_more():
    cat = catalog()
    assert sum(plan(s, 99).value for s in cat.values()) > sum(plan(s, 95).value for s in cat.values())


def test_rule_instruction():
    cat = catalog()
    i = rule_instruction("ignore the promo spike on ghee and use 99%", cat)
    assert i.service_level == 99 and i.exclude_spike == ["GHEE1"] and not i.include_spike
    assert rule_instruction("keep the ghee spike", cat).include_spike == ["GHEE1"]
    assert rule_instruction("go to 97%", cat).service_level is None


def test_words_change_the_plan_in_place():
    c = Client("w")
    c.say("plan next week")
    v95 = c.plan()["kpi"]["value"]
    out = c.say("go to 98% service level")
    assert c.plan()["kpi"]["sl"] == "98%" and c.plan()["kpi"]["value"] != v95 and "up" in out["reply"]
    c.say("keep the ghee spike in the forecast")
    assert c.plan()["settings"]["spikes"] == ["GHEE1"]
    c.press("recalculate", sl=["95"], spikes=[])
    assert c.plan()["kpi"]["value"] == v95


def test_po_drafts_and_custom_quantity_checks():
    c = Client("p")
    c.say("plan next week")
    cards = copy.deepcopy(c.plan()["cards"])
    ghee = next(x for x in cards if x["sku"] == "GHEE1")
    ghee["decision"], ghee["qty"] = ["custom"], "100"
    assert "cases of 12" in c.press("create_pos", items=cards)["reply"]
    ghee["qty"] = "132"
    next(x for x in cards if x["sku"] == "NOOD")["decision"] = ["skip"]
    out = c.press("create_pos", items=cards)
    pos = c.data[c.surfaces["pos"]]["pos"]
    assert any("Cow ghee 1 L × 132" in p["lines"] for p in pos)
    assert not any("Instant noodles" in p["lines"] for p in pos)
    assert "category manager" in out["reply"]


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


def test_llm_instruction_only_touches_real_settings():
    cat = catalog()
    i = llm_instruction(FakeLLM({"service_level": 99, "include_spike": ["GHEE1", "CAVIAR"], "exclude_spike": []}),
                        "be safer on ghee", cat)
    assert i.service_level is None and i.include_spike == ["GHEE1"]  # 99 wasn't in the message


def test_llm_failure_falls_back():
    agent, s = ReplenishmentPlannerAgent(), Session(id="f")
    agent.handle(s, FakeLLM(LLMError("x")), "plan next week", None, None)
    turn = agent.handle(s, FakeLLM(LLMError("timeout")), "go to 98% service level", None, None)
    assert any("rules instead" in n for n in turn.notes) and s.state["sl"] == 98
