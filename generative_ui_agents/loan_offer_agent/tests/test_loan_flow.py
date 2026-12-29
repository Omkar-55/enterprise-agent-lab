"""Mock-mode tests, including the A2UI 1.0 callAgentFunction round trip."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM, LLMError  # noqa: E402
from a2ui_kit.server import Session, create_app  # noqa: E402
from agent import LENDING, LoanOfferAgent  # noqa: E402
from intake import llm_profile, rule_profile  # noqa: E402
from lending import PRODUCTS, Profile, apr, emi, inr, quote  # noqa: E402

STORY = "I need a personal loan of 5 lakh for my sister's wedding. I earn 1.2L a month and pay 15k EMI on my car. 3 years."


def test_maths():
    assert round(emi(500000, 11.25, 36)) == 16429
    assert inr(1234567) == "₹12,34,567"
    e = emi(500000, 11.25, 36)
    assert 11.25 < apr(500000, 5000, e, 36) < 12.5  # fee pushes APR above the headline rate
    prof = Profile(monthly_income=120000, existing_emi=15000)
    assert quote("pl_standard", 500000, 36, prof).affordable
    assert not quote("pl_standard", 2500000, 24, prof).affordable
    assert "salary account" in quote("pl_preapproved", 300000, 24, prof).problem


def test_intake_rules():
    p = rule_profile(STORY)
    assert (p.monthly_income, p.existing_emi, p.amount, p.tenure, p.purpose) == (120000, 15000, 500000, 36, "wedding")
    assert rule_profile("income 18 LPA, need 2 lakh").monthly_income == 150000
    p = rule_profile("8 lakh renovation, salary 95,000 per month to my salary account with you, home loan with you")
    assert p.salary_account and p.home_loan


class C:
    def __init__(self, sid):
        self.c = TestClient(create_app(LoanOfferAgent(), HERE / "static"))
        self.sid = sid

    def post(self, **body):
        r = self.c.post("/api/turn", json={"sessionId": self.sid, **body})
        assert r.status_code == 200, r.text
        d = r.json()
        for m in d["messages"]:
            if "createSurface" in m:
                self.surface = m["createSurface"]
        return d

    def act(self, name, **ctx):
        return self.post(action={"version": "1.0", "action": {"name": name, "surfaceId": self.surface["surfaceId"],
                                                              "sourceComponentId": name, "timestamp": "t", "context": ctx}})

    def fn(self, name, **args):
        return self.post(rpc={"version": "1.0", "callAgentFunction": {
            "surfaceId": self.surface["surfaceId"], "functionCallId": "fc-9",
            "callFunction": {"@call": name, "catalogId": LENDING, "args": args}}})["messages"][0]


def test_full_flow_with_agent_functions():
    c = C("a")
    c.post(message=STORY)
    comps = {x["id"]: x for x in c.surface["components"]}
    assert comps["emi_tile"]["value"]["@call"] == "quoteEmi"  # bound to an agent function
    loan = c.surface["dataModel"]["loan"]
    assert loan == {"product": ["pl_standard"], "amount": 500000, "tenure": 36}

    r = c.fn("quoteEmi", product="pl_standard", amount=500000, tenureMonths=36)
    assert r == {"version": "1.0", "agentFunctionResponse": {"functionCallId": "fc-9", "value": "₹16,429 / month"}}
    r = c.fn("checkAffordability", product="pl_standard", amount=2000000, tenureMonths=24)
    assert r["agentFunctionResponse"]["value"]["valid"] is False
    r = c.fn("noSuchFunction", product="pl_standard", amount=1, tenureMonths=1)
    assert r["agentFunctionResponse"]["error"]["code"] == "UNKNOWN_FUNCTION"

    assert "above what fits" in c.act("review", loan={**loan, "amount": 2000000, "tenure": 24})["reply"]
    c.act("review", loan=loan)
    kfs = {row["item"]: row["value"] for row in c.surface["dataModel"]["kfs"]}
    assert kfs["Processing fee"] == "₹5,000" and kfs["Net amount you receive"] == "₹4,95,000"
    assert "both confirmations" in c.act("submit", consent={"kfs": True, "bureau": False})["reply"].lower()
    assert "DBL-" in c.act("submit", consent={"kfs": True, "bureau": True})["reply"]


def test_missing_income_asks_with_a_form():
    c = C("b")
    d = c.post(message="I want a loan for travel")
    assert "income" in d["reply"] and c.surface["components"][2]["id"] == "title"
    d = c.act("set_profile", about={"income": 80000, "emi": 0, "salary_account": True, "home_loan": False})
    assert c.surface["dataModel"]["loan"]["product"] == ["pl_preapproved"]
    assert any(r["product"] == "Pre-approved personal loan" for r in c.surface["dataModel"]["offers"])


def test_follow_up_updates_profile_and_change_keeps_choice():
    c = C("c")
    c.post(message=STORY)
    c.post(message="Sorry, I actually pay 30k EMI")
    assert "₹30,000" in next(x for x in c.surface["components"] if x["id"] == "profile")["text"]
    loan = {"product": ["pl_standard"], "amount": 300000, "tenure": 48}
    c.act("review", loan=loan)
    c.act("change")
    assert c.surface["dataModel"]["loan"] == loan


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


def test_llm_profile_bounds_and_fallback():
    p = llm_profile(FakeLLM({"monthly_income": -5, "existing_emi": 12000, "amount": 500000, "tenure_months": 0,
                             "salary_account": True, "home_loan": False, "purpose": "yacht"}), "My EMI is 12,000 a month")
    assert (p.monthly_income, p.existing_emi, p.tenure, p.purpose) == (0, 12000, 36, "other")
    assert p.amount == 0  # 5 lakh isn't in the message, so it's the model's guess and is dropped
    p = llm_profile(FakeLLM({"monthly_income": 100000, "existing_emi": 0, "amount": 500000, "tenure_months": 36,
                             "salary_account": False, "home_loan": False, "purpose": "other"}),
                    "I earn 12 lakh a year and need 5 lakh over 3 years")
    assert (p.monthly_income, p.amount, p.tenure) == (100000, 500000, 36)  # yearly income and years both read
    s = Session(id="f")
    turn = LoanOfferAgent().handle(s, FakeLLM(LLMError("timeout")), STORY, None, None)
    assert any("used rules instead" in n for n in turn.notes) and s.validator.check(turn.messages) == []
