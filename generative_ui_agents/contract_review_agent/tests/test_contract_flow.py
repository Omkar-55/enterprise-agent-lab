"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation
accepted every message, including per-clause decisions in the List template."""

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
from agent import ContractReviewAgent  # noqa: E402
from extract import llm_params, rule_params  # noqa: E402
from playbook import CLAUSES, grade  # noqa: E402

TEXT = {cid: t for cid, _, t in CLAUSES}


class Client:
    def __init__(self, sid):
        self.c = TestClient(create_app(ContractReviewAgent(), HERE / "static"))
        self.sid, self.surfaces, self.data = sid, {}, {}

    def say(self, text):
        return self._post({"message": text})

    def press(self, name, **context):
        return self._post({"action": {"version": "1.0", "action": {
            "name": name, "surfaceId": self.surfaces["review"], "sourceComponentId": name,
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
        return out

    def cards(self):
        return copy.deepcopy(self.data[self.surfaces["review"]]["clauses"])


def test_rules_read_every_clause():
    got = {cid: rule_params(cid, t) for cid, t in TEXT.items()}
    assert got["fees"]["payment_days"] == 15 and got["term"]["renewal_notice_days"] == 90
    assert got["liability"]["cap_months"] == 3 and got["data"]["breach_notice_hours"] == 168
    assert got["law"]["governing_law"] == "State of Delaware" and got["sla"]["availability_pct"] == 99.5


def test_grading_against_the_playbook():
    assert grade("liability", {"cap_months": 3}).grade == "red"
    assert grade("liability", {"cap_months": 6}).grade == "amber"
    assert grade("liability", {"cap_months": 12}).grade == "green"
    assert grade("termination", {}).grade == "red"  # no convenience right at all
    assert grade("law", {"governing_law": "India"}).grade == "green"
    assert grade("data", {"breach_notice_hours": 48}).redline == ""


def test_review_surface_counts_and_defaults():
    c = Client("r")
    out = c.say("review the contract")
    kpi = c.data[c.surfaces["review"]]["kpi"]
    assert (kpi["red"], kpi["amber"], kpi["green"]) == ("6", "2", "2")
    assert "limitation of liability" in out["reply"]
    assert {x["decision"][0] for x in c.cards() if x["grade"] == "green"} == {"accept"}


def test_pack_rules_red_needs_legal_amber_needs_a_note():
    c = Client("p")
    c.say("review the contract")
    cards = c.cards()
    by = {x["id"]: x for x in cards}
    by["liability"]["decision"] = ["accept"]
    by["assignment"]["decision"] = ["accept"]
    out = c.press("build_pack", clauses=cards)
    assert "only legal can accept" in out["reply"] and "note" in out["reply"]
    by["liability"]["decision"] = ["escalate"]
    by["assignment"]["comment"] = "Affiliate assignment is fine for us"
    out = c.press("build_pack", clauses=cards)
    pack = c.data[c.surfaces["pack"]]
    assert pack["redlines"][0]["priority"] == "Must have"
    assert [e["clause"] for e in pack["escalated"]] == ["9. Limitation of liability"]
    assert "Data protection" in pack["cover"] and "legal team" in pack["cover"]


def test_green_clause_cannot_be_redlined_without_wording():
    c = Client("g")
    c.say("review the contract")
    cards = c.cards()
    next(x for x in cards if x["id"] == "indemnity")["decision"] = ["redline"]
    assert "no suggested wording" in c.press("build_pack", clauses=cards)["reply"]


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


def test_model_values_need_matching_evidence():
    ok, dropped = llm_params(FakeLLM({"params": [
        {"name": "cap_months", "value": 3, "evidence": "fees paid by Customer in the three (3) months"}]}),
        "liability", TEXT["liability"])
    assert ok == {"cap_months": 3} and not dropped
    ok, dropped = llm_params(FakeLLM({"params": [
        {"name": "cap_months", "value": 12, "evidence": "fees paid by Customer in the three (3) months"}]}),
        "liability", TEXT["liability"])
    assert ok == {} and dropped == ["cap_months"]  # evidence doesn't contain 12
    ok, dropped = llm_params(FakeLLM({"params": [
        {"name": "breach_notice_hours", "value": 168, "evidence": "within seven (7) days of becoming aware"}]}),
        "data", TEXT["data"])
    assert ok == {"breach_notice_hours": 168}
    ok, dropped = llm_params(FakeLLM({"params": [
        {"name": "governing_law", "value": "India", "evidence": "governed by the laws of India"}]}),
        "law", TEXT["law"])
    assert ok == {} and dropped == ["governing_law"]  # quote isn't in the clause


def test_model_failure_falls_back_per_clause():
    agent, s = ContractReviewAgent(), Session(id="f")
    turn = agent.handle(s, FakeLLM(LLMError("timeout")), "review", None, None)
    assert sum("read with rules" in n for n in turn.notes) == len(CLAUSES)
    assert s.validator.check(turn.messages) == []


def test_scenario_eval_dev_set_and_heldout_floor():
    import eval_clauses as ev
    from a2ui_kit import evals
    dev = evals.run(evals.load(ev.HERE / "eval" / "cases.jsonl"), ev.rules)
    assert dev["passed"] == dev["n"], dev["misses"]
    test = evals.run(evals.load(ev.HERE / "eval" / "test.jsonl"), ev.rules)
    assert test["unreviewed"] == 0


def test_unclear_clauses_go_to_a_lawyer_not_to_green():
    from extract import rule_params
    from playbook import grade
    p = rule_params("term", "The term renews unless either party objects in good time.")
    assert p.get("_review") and grade("term", p).grade == "unknown"   # never "no automatic renewal"
    assert grade("fees", rule_params("fees", "Customer pays invoices within 30 days.")).grade == "amber"
