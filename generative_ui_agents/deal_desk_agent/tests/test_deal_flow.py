"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation
accepted every message, including the slider, chips and templated options."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM, LLMError  # noqa: E402
from a2ui_kit.server import Session, create_app  # noqa: E402
from agent import DealDeskAgent  # noqa: E402
from intake import llm_ask, rule_ask  # noqa: E402
from pricing import Config, options_for_target, price  # noqa: E402

NORTHWIND = ("Northwind Foods wants 6 sites, 180 users, analytics and premium support, 1 year, and 25% off. "
             "They have a quote from Stackly.")


class Client:
    def __init__(self, sid):
        self.c = TestClient(create_app(DealDeskAgent(), HERE / "static"))
        self.sid, self.surfaces, self.data = sid, {}, {}

    def say(self, text):
        return self._post({"message": text})

    def press(self, name, **context):
        return self._post({"action": {"version": "1.0", "action": {
            "name": name, "surfaceId": self.surfaces["quote"], "sourceComponentId": name,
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

    def quote(self):
        return self.data[self.surfaces["quote"]]


def test_rule_intake():
    a = rule_ask(NORTHWIND)
    assert (a.customer, a.sites, a.users, a.term_years, a.asked_discount, a.competitor) == \
        ("Northwind Foods", 6, 180, 1, 0.25, "Stackly")
    assert a.addons == ["analytics", "premium_support"]
    assert rule_ask("Quote 40 users at one site").sites == 1


def test_pricing_policy():
    base = Config(6, 180, ["analytics"], 1, "annual", 0.0)
    assert price(base).approver == "Account executive"
    assert price(Config(6, 180, [], 1, "annual", 0.15)).approver == "Sales manager"
    deep = price(Config(6, 180, [], 1, "annual", 0.45))
    assert deep.approver == "CFO" and deep.margin < 0.6
    assert "Services" in price(Config(1, 50, [], 1, "annual", 0, 0.2)).problems[0]
    assert price(Config(6, 180, [], 1, "quarterly")).acv > price(Config(6, 180, [], 1, "annual")).acv
    assert price(Config(6, 180, [], 3, "annual")).acv < price(Config(6, 180, [], 1, "annual")).acv


def test_options_reach_the_ask_with_less_approval():
    opts = options_for_target(Config(6, 180, ["analytics", "premium_support"]), 0.25)
    assert opts and all(d.effective_discount >= 0.25 for _, d in opts)
    assert opts[0][1].approver == "Sales manager" and opts[0][0].term_years == 3


def test_quote_surface_and_options_button():
    c = Client("q")
    out = c.say(NORTHWIND)
    assert "VP sales" in out["reply"] and "Sales manager" in out["reply"]
    assert c.quote()["kpi"]["off"] == "25.0%"
    c.press("use_option", option=0)
    assert c.quote()["kpi"]["approver"] == "Sales manager" and c.quote()["cfg"]["term"] == ["3"]


def test_recalculate_and_services_cap():
    c = Client("r")
    c.say(NORTHWIND)
    cfg = dict(c.quote()["cfg"], services_discount=15)
    assert "Services can't" in c.press("recalculate", cfg=cfg)["reply"]
    cfg = dict(c.quote()["cfg"], discount=45)
    c.press("recalculate", cfg=cfg)
    assert c.quote()["kpi"]["approver"] == "CFO"
    assert "numbers" in c.press("recalculate", cfg=dict(cfg, users="abc"))["reply"]


def test_submit_needs_a_reason_above_authority():
    c = Client("s")
    c.say(NORTHWIND)
    cfg = c.quote()["cfg"]
    assert "reason" in c.press("submit", cfg=cfg, justification="")["reply"]
    out = c.press("submit", cfg=cfg, justification="Stackly offered 27% off; Northwind is a lighthouse logo in food.")
    chain = c.data[c.surfaces["approval"]]["chain"]
    assert [x["approver"] for x in chain] == ["Sales manager", "VP sales"] and "Sales manager first" in out["reply"]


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


def test_llm_ask_drops_numbers_not_in_the_message():
    a = llm_ask(FakeLLM({"customer": "Northwind Foods", "sites": 6, "users": 1800, "addons": ["analytics", "crm"],
                         "term_years": 3, "payment": "annual", "asked_discount_pct": 35, "competitor": "Oracle"}),
                NORTHWIND)
    assert a.sites == 6 and a.users is None and a.asked_discount is None
    assert {"users", "asked_discount"} <= set(a.dropped) and a.addons == ["analytics"] and a.competitor == ""


def test_llm_failure_falls_back():
    agent, s = DealDeskAgent(), Session(id="f")
    turn = agent.handle(s, FakeLLM(LLMError("timeout")), NORTHWIND, None, None)
    assert any("rules instead" in n for n in turn.notes) and s.validator.check(turn.messages) == []


def test_scenario_eval_dev_set_and_heldout_floor():
    import eval_intake as ev
    from a2ui_kit import evals
    dev = evals.run(evals.load(ev.HERE / "eval" / "cases.jsonl"), ev.rules)
    assert dev["passed"] == dev["n"], dev["misses"]
    test = evals.run(evals.load(ev.HERE / "eval" / "test.jsonl"), ev.rules)
    assert test["unreviewed"] == 0


def test_unread_terms_are_sent_back_to_the_rep():
    from intake import rule_ask
    a = rule_ask("Contoso wants 4 sites and 250 users, and a hefty discount")
    assert a.review and "discount" in a.review_why and a.asked_discount is None
    assert not rule_ask("Contoso wants 4 sites, 250 users, 1 year, 10% off").review


def test_compare_mode_prints_rules_and_model_side_by_side(monkeypatch, capsys):
    import a2ui_kit.llm as llm_mod
    import eval_intake as ev
    from a2ui_kit import evals

    class Fake:
        is_mock, provider, model = False, "fake", "scripted"

    monkeypatch.setattr(llm_mod, "get_llm", lambda: Fake())
    monkeypatch.setattr(sys, "argv", ["eval_intake.py", "--compare"])
    evals.main(ev.HERE, ev.rules, lambda llm: (lambda c: {**ev.rules(c), "competitor": "X"}), sets=("test.jsonl",))
    out = capsys.readouterr().out
    assert "rules" in out and "model (fake / scripted)" in out and "UNREVIEWED" in out
