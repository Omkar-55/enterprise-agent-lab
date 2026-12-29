"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation
accepted every message, including the nested per-access buttons."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM, LLMError  # noqa: E402
from a2ui_kit.server import create_app  # noqa: E402
from agent import AccessReviewAgent  # noqa: E402
from narrative import facts, llm_summary, rule_summary  # noqa: E402
from review import can_certify, decide, recommend, users  # noqa: E402


class Client:
    def __init__(self, sid="a"):
        self.c = TestClient(create_app(AccessReviewAgent(), HERE / "static"))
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


def by_id():
    return {u.id: u for u in users()}


def rec(u, ent):
    return recommend(u, next(g for g in u.grants if g.ent == ent))


def test_recommendations_cover_leaver_mover_dormant_and_never_used():
    u = by_id()
    assert rec(u["sameer"], "bi_viewer")[0] == "revoke" and "left" in rec(u["sameer"], "bi_viewer")[1]
    assert rec(u["lata"], "treasury_release")[0] == "revoke"            # left over from Treasury
    assert rec(u["lata"], "payroll_run")[0] == "keep"
    assert rec(u["meghna"], "bi_viewer")[0] == "revoke"                 # 180 days unused
    assert rec(u["rahul"], "payroll_run")[1] == "Never used since it was granted."


def test_conflicts_revoke_the_extra_side_and_leave_role_conflicts_to_the_reviewer():
    u = by_id()
    assert rec(u["kiran"], "erp_vendor_edit")[0] == "revoke"            # ad hoc, not in the AP lead role
    assert rec(u["kiran"], "erp_ap_approve")[0] == "keep"
    assert rec(u["ishaan"], "treasury_release")[0] == "review"          # one-person team: both in the role
    assert rec(u["fatima"], "erp_gl_approve")[0] == "keep"              # two approvals, no conflict


def test_decisions_enforce_conflicts_and_leavers():
    u = by_id()
    assert "Keep with control" in decide(u["ishaan"], "treasury_release", "keep")
    assert decide(u["ishaan"], "treasury_release", "keep_control") == ""
    assert decide(u["ishaan"], "erp_ap_clerk", "keep") == ""            # the other side is now controlled
    assert "can only be revoked" in decide(u["sameer"], "erp_ap_clerk", "keep")
    assert "no conflict" in decide(u["fatima"], "bi_viewer", "keep_control")
    assert decide(u["kiran"], "erp_vendor_edit", "revoke") == "" and decide(u["kiran"], "erp_ap_approve", "keep") == ""
    assert any("still need" in p for p in can_certify(list(u.values())))


class FakeLLM(LLM):
    def __init__(self, reply):
        super().__init__(provider="fake", model="scripted")
        self.reply = reply

    def complete_json(self, system, user, schema, **kw):
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_audit_summary_from_a_model_must_match_the_facts():
    us = users()
    for u in us:
        for g in u.grants:
            g.decision = "revoke" if recommend(u, g)[0] == "revoke" else "keep"
    f = facts(us)
    good = f"Neha Kapoor certified the review. {f['revoked']} items were revoked and {f['kept']} kept."
    assert llm_summary(FakeLLM({"summary": good}), f) == (good, "model")
    bad = f"Neha Kapoor certified the review. {f['revoked'] + 3} items were revoked."
    text, source = llm_summary(FakeLLM({"summary": bad}), f)
    assert text == rule_summary(f) and "didn't match" in source
    invented = "Neha Kapoor certified it. Ravi Teja keeps payroll access."
    assert llm_summary(FakeLLM({"summary": invented}), f)[0] == rule_summary(f)
    assert llm_summary(FakeLLM(LLMError("down")), f)[1] == "rules (model failed)"


def test_flow_accept_then_judgment_call_then_certify():
    c = Client()
    out = c.say("Start the review")
    assert "9 people, 27 access items" in out["reply"] and c.data["kpi"]["sod"] == "5"
    assert "Not yet" in c.press("certify")["reply"]
    out = c.press("accept_all")
    assert "Applied 25" in out["reply"] and "Ishaan Gupta" in out["reply"]
    assert c.data["kpi"]["sod"] == "1"
    assert "Keep with control" in c.press("keep", user="ishaan", ent="treasury_release")["reply"]
    c.press("keep_control", user="ishaan", ent="treasury_release")
    c.press("keep", user="ishaan", ent="erp_ap_clerk")
    out = c.press("keep", user="meghna", ent="bi_viewer")
    assert "against the recommendation" in out["reply"]
    assert c.data["status"] == "Ready"
    out = c.press("certify")
    assert "7 revocation tickets" in out["reply"] and c.data["status"] == "Certified"
    assert c.data["tickets"][0]["ticket"] == "IAM-8801"
    assert "1 decision went against the recommendation" in c.data["summary"]
    assert "locked" in c.press("revoke", user="kiran", ent="bi_viewer")["reply"]


def test_nested_rows_carry_their_own_ids_and_stale_screens_are_refused():
    c = Client("n")
    c.say("Start the review")
    kiran = c.data["people"][0]["grants"]
    assert {r["user"] for r in kiran} == {"kiran"} and kiran[2]["ent"] == "erp_vendor_edit"
    assert "isn't in this review" in c.press("keep", user="nobody", ent="bi_viewer")["reply"]
    old = c.surface
    c.say("Restart the review")
    c.surface = old
    assert "out of date" in c.press("accept_all")["reply"]


def test_chat_questions_answer_from_the_rules():
    c = Client("q")
    c.say("Start the review")
    out = c.say("Why does Rahul have payroll run?")
    assert "Never used" in out["reply"]
    assert "Kiran Rao" in c.say("Show conflicts")["reply"]
