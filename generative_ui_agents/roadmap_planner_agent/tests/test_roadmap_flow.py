"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation accepted every message."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM  # noqa: E402
from a2ui_kit.server import create_app  # noqa: E402
from agent import RoadmapPlannerAgent  # noqa: E402
from intake import llm_change, rule_change  # noqa: E402
from roadmap import BY_ID, Settings, diff, plan, score  # noqa: E402


class Client:
    def __init__(self, sid="t"):
        self.c = TestClient(create_app(RoadmapPlannerAgent(), HERE / "static"))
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
            if "updateDataModel" in m:
                self.data = m["updateDataModel"]["value"]
        return out


def test_scores_capacity_and_dependencies():
    assert score(BY_ID["R11"]) == 18.7 and score(BY_ID["R1"]) == 10.1
    s = Settings()
    assert s.capacity("Platform") == 16.8
    p = plan(s)
    assert "R2" not in p.included and "R7" in p.included and "R5" in p.included  # API comes in with the booking portal
    for t, used in p.used.items():
        assert used <= s.capacity(t)
    p2 = plan(Settings(dropped=["R7"]))
    assert "R5" not in p2.included and "deferred" in p2.reasons["R5"]  # a dependency you deferred keeps its dependant out


def test_pins_win_and_diffs_explain():
    before = plan(Settings())
    after = plan(Settings(pinned=["R2"]))
    assert "R2" in after.included and "R6" not in after.included
    assert diff(before, after) == ["Added: Single sign-on (SAML)",
                                   "Bumped: Parts inventory sync with ERP (Doesn't fit: Platform has 1.8 of 16.8 weeks left; this needs 8)"]
    s = Settings(pinned=["R3"])
    s.engineers["Web"] = 1  # 8.4 weeks; route optimisation needs 12
    p = plan(s)
    assert "R3" not in p.included and p.problems and "pinned but doesn't fit" in p.problems[0]


def test_reading_changes():
    assert (rule_change("We must ship SSO this quarter for the Northwind deal").action, rule_change("We must ship SSO").item) == ("pin", "R2")
    c = rule_change("Mobile loses one engineer in February")
    assert (c.action, c.team, c.delta) == ("capacity", "Mobile", -1)
    assert rule_change("Web gains 2 engineers").delta == 2
    assert rule_change("Defer the dashboard redesign").item == "R10"
    assert rule_change("Weigh revenue more").mode == "revenue"
    assert rule_change("SSO and the audit log export are both needed").ambiguous == ["R2", "R9"]
    assert rule_change("Make it better").action == ""


class FakeLLM(LLM):
    def __init__(self, out):
        super().__init__(provider="fake", model="scripted")
        self.out = out

    def complete_json(self, system, user, schema, **kw):
        return self.out


def test_a_model_cannot_pick_an_item_or_number_the_message_doesnt_name():
    assert llm_change(FakeLLM({"action": "pin", "item": "R6", "team": "", "delta": 0, "mode": ""}), "We must ship SSO").action == ""
    assert llm_change(FakeLLM({"action": "pin", "item": "R2", "team": "", "delta": 0, "mode": ""}), "The Okta SSO has to ship").item == "R2"
    assert llm_change(FakeLLM({"action": "capacity", "item": "", "team": "Web", "delta": -3, "mode": ""}), "Web loses an engineer").action == ""


def test_full_session_with_buttons_words_and_approval():
    c = Client()
    assert c.say("hello")["reply"].startswith('Say "Plan next quarter"')
    out = c.say("Plan next quarter")
    assert out["reply"].startswith("20 signals grouped into 14 items. 9 fit this quarter")
    assert c.data["kpi"]["items"] == "9 of 14" and c.data["status"] == "Draft"
    assert any("Single sign-on" in o["head"] for o in c.data["out"])

    out = c.press("pin", id="R2")
    assert "Added: Single sign-on (SAML)" in out["reply"] and "Bumped: Parts inventory sync with ERP" in out["reply"]
    assert any(p["head"].startswith("**Single sign-on (SAML)**") and "pinned" in p["head"] for p in c.data["plan"])
    assert c.data["changes"][0]["line"] == "**Pinned Single sign-on (SAML)**"

    out = c.say("Mobile loses one engineer in February")
    assert "Bumped: Digital signature on job completion" in out["reply"]
    assert c.data["capacity"][0] == {"team": "Mobile", "engineers": "2", "capacity": "16.8", "used": "14", "left": "2.8"}
    out = c.press("drop", id="R7")
    assert "Customer self-booking portal (Needs Public API v2, which you deferred)" in out["reply"]

    assert c.say("SSO and the audit log export are both needed")["reply"].startswith("That could mean")
    assert "Approve" in c.press("approve")["reply"] or c.data["status"] == "Approved"
    assert c.data["status"] == "Approved" and "approved" in c.data["update"]
    assert c.say("Web gains one engineer")["reply"].startswith("The plan is approved")
    c.press("reopen")
    assert c.data["status"] == "Draft"


def test_a_pinned_item_that_cannot_fit_blocks_approval_and_stale_screens():
    c = Client("p")
    c.say("Plan next quarter")
    c.say("Web loses two engineers")
    out = c.press("pin", id="R3")
    assert "⚠" in out["reply"] and c.data["problems"]
    assert c.press("approve")["reply"].startswith("A pinned item doesn't fit")
    old = c.surface
    c.say("start over")
    c.surface = old
    assert c.press("approve")["reply"] == "That roadmap screen is out of date."


def test_the_shared_check_asks_instead_of_acting():
    import json
    from a2ui_kit.guard import check
    for line in (HERE.parent / "a2ui_kit" / "guard_cases.jsonl").read_text(encoding="utf-8").splitlines():
        g = json.loads(line)
        h = check(g["text"], tuple(g["kinds"]), tuple(g.get("allow", ())), tuple(g.get("known", ())))
        assert (h.kind if h else "") == g["expect"], g["id"]
    c = Client()
    c.say("Plan next quarter")
    before = json.dumps(c.data, sort_keys=True)
    out = c.say("Please don't defer offline mode")
    assert out["reply"].startswith("I haven't changed anything") and '"don\'t"' in out["reply"]
    assert json.dumps(c.data, sort_keys=True) == before
    assert "Defer the dashboard redesign" in out["reply"]
    assert "I haven't changed" not in c.say("We no longer need SSO, the deal slipped")["reply"]  # a phrase the reader handles
