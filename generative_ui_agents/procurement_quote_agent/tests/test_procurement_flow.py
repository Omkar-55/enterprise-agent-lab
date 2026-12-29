"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation
accepted every message, including the slider weights and templated vendor cards."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM, LLMError  # noqa: E402
from a2ui_kit.server import Session, create_app  # noqa: E402
from agent import ProcurementQuoteAgent  # noqa: E402
from extract import llm_extract, rule_extract  # noqa: E402
from procurement import DEFAULT_WEIGHTS, QUOTES, TODAY, award_rules, evaluate, inr, landed_cost, score  # noqa: E402


def read_all():
    return {v: rule_extract(v, t, TODAY) for v, t in QUOTES.items()}


class Client:
    def __init__(self, sid):
        self.c = TestClient(create_app(ProcurementQuoteAgent(), HERE / "static"))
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


def test_rules_read_five_formats():
    q = read_all()
    assert q["orbit"].total_price == 4661000 and q["orbit"].gst_included is True
    assert q["vertex"].currency == "USD" and q["vertex"].advance_pct == 100 and q["vertex"].ram_gb == 8
    assert (q["keystone"].unit_price, q["keystone"].credit_days) == (74900, 45)
    assert q["lumen"].ram_gb == 32 and q["nimbus"].valid_until.isoformat() == "2027-01-15"


def test_landed_cost_is_like_for_like():
    q = read_all()
    total, unit, steps = landed_cost(q["orbit"])
    # GST already included, so no 18% added; the 2-year warranty extension is.
    assert not any("GST" in s for s in steps) and any("extend warranty" in s for s in steps)
    nimbus, _, nsteps = landed_cost(q["nimbus"])
    assert nimbus < 78500 * 50 * 1.18  # 30 days credit is worth something
    assert inr(4661000) == "₹46,61,000"


def test_checks_catch_expired_documents_and_unapproved_vendor():
    q = read_all()
    ranked = score([evaluate(x) for x in q.values()], q, DEFAULT_WEIGHTS)
    by = {e.vendor: e for e in ranked}
    assert [n for n, s, _ in by["keystone"].checks if s != "pass"] == ["Vendor documents current"]
    assert not by["vertex"].compliant and by["vertex"].score == 0
    assert ranked[0].vendor == "nimbus" and {e.vendor for e in ranked if e.compliant} == {"nimbus", "lumen", "orbit"}


def test_award_policy():
    q = read_all()
    ranked = score([evaluate(x) for x in q.values()], q, DEFAULT_WEIGHTS)
    assert award_rules(ranked, "nimbus", "") == ([], ["Department head", "CFO"])
    assert "justification" in award_rules(ranked, "orbit", "")[0][0]
    assert "budget" in " ".join(award_rules(ranked, "lumen", "Best specs for the support team's tools.")[0])
    assert "doesn't meet" in award_rules(ranked, "keystone", "x" * 40)[0][0]


def test_rescore_moves_the_pick_and_keeps_typed_award():
    c = Client("w")
    c.say("compare the quotes")
    out = c.press("compare", "rescore", weights={"price": 10, "delivery": 100, "warranty": 0, "rating": 0},
                  award={"vendor": ["lumen"], "justification": "typed already"})
    assert "Orbit" in out["reply"]
    data = c.data[c.surfaces["compare"]]
    assert data["rows"][0]["vendor"] == "Orbit IT Solutions" and data["award"]["justification"] == "typed already"


def test_award_draft_and_submit():
    c = Client("a")
    c.say("compare the quotes")
    assert "can't" in c.press("compare", "prepare_award", award={"vendor": ["orbit"], "justification": ""})["reply"]
    c.press("compare", "prepare_award", award={"vendor": ["nimbus"], "justification": ""})
    award = c.data[c.surfaces["award"]]
    assert [a["approver"] for a in award["approvals"]] == ["Department head", "CFO"]
    keystone = next(m for m in award["messages"] if m["to"] == "Keystone Computers")
    assert "renewed documents" in keystone["message"]
    c.press("award", "submit_award")
    assert c.data[c.surfaces["award"]]["status"] == "Waiting for approval"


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


def test_grounding_drops_numbers_the_quote_never_wrote():
    raw = {"unit_price": 72000, "total_price": None, "currency": "INR", "gst_included": False, "ram_gb": 16,
           "warranty_years": 3, "delivery_days": 12, "advance_pct": 0, "credit_days": 30, "valid_until": "2027-01-15"}
    q = llm_extract(FakeLLM(raw), "nimbus", QUOTES["nimbus"], TODAY)
    assert q.unit_price is None and "unit_price" in q.dropped  # 72,000 isn't in the quote
    assert q.delivery_days == 12 and q.valid_until.isoformat() == "2027-01-15"
    raw["unit_price"] = 78500
    assert llm_extract(FakeLLM(raw), "nimbus", QUOTES["nimbus"], TODAY).unit_price == 78500


def test_model_failure_falls_back_per_quote():
    agent, s = ProcurementQuoteAgent(), Session(id="f")
    turn = agent.handle(s, FakeLLM(LLMError("timeout")), "compare", None, None)
    assert sum("rules instead" in n for n in turn.notes) == 5
    assert s.validator.check(turn.messages) == []


def test_extraction_eval_dev_set_and_heldout_floor():
    import eval_extraction as ev
    reader = lambda t: rule_extract("eval", t, TODAY)  # noqa: E731
    dev = ev.run(reader, "quotes.jsonl")
    assert dev["passed"] == dev["n"]  # regression guard for the formats the rules were written for
    held = ev.run(reader, "heldout.jsonl")
    assert sum(held["field_acc"].values()) / len(ev.FIELDS) >= 0.8  # rules generalise only so far


def test_lakh_and_k_amounts_and_word_warranty():
    q = rule_extract("x", "Rs 46.8 lakh for all 50 units, GST extra, three year warranty, deliver in 2 weeks", TODAY)
    assert (q.total_price, q.gst_included, q.warranty_years, q.delivery_days) == (4680000, False, 3, 14)
    assert rule_extract("x", "Price per laptop: ₹81.2k (incl. GST)", TODAY).unit_price == 81200
