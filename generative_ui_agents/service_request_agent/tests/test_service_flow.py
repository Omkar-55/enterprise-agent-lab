"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation
accepted every message, including the inbox's templated cards."""

import os
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM, LLMError  # noqa: E402
from a2ui_kit.server import Session, create_app  # noqa: E402
from agent import ServiceRequestAgent  # noqa: E402
from directory import APPS, PEOPLE, route, validate  # noqa: E402
from intake import llm_intake, rule_intake  # noqa: E402

TODAY = date(2026, 12, 28)


class Client:
    """Keeps every live surface by prefix (form, track, inbox), like the browser does."""

    def __init__(self, sid):
        self.c = TestClient(create_app(ServiceRequestAgent(today=TODAY), HERE / "static"))
        self.sid, self.surfaces, self.data = sid, {}, {}

    def say(self, text):
        return self._post({"message": text})

    def press(self, surface_prefix, name, **context):
        sid = self.surfaces[surface_prefix]
        return self._post({"action": {"version": "1.0", "action": {
            "name": name, "surfaceId": sid, "sourceComponentId": name,
            "timestamp": "2026-12-28T10:00:00Z", "context": context}}})

    def _post(self, body):
        r = self.c.post("/api/turn", json={"sessionId": self.sid, **body})
        assert r.status_code == 200, r.text
        out = r.json()
        for m in out["messages"]:
            if "createSurface" in m:
                sid = m["createSurface"]["surfaceId"]
                key = sid.split("-")[0]
                self.surfaces[key] = sid
                self.data[sid] = m["createSurface"]["dataModel"]
            if "updateDataModel" in m:
                u = m["updateDataModel"]
                self.data[u["surfaceId"]] = u.get("value", u)
        return out

    def submit(self, text, **overrides):
        self.say(text)
        form = dict(self.data[self.surfaces["form"]]["form"], **overrides)
        return self.press("form", "submit_request", form=form)


def test_rule_intake_reads_three_kinds():
    a = rule_intake("I need Salesforce pipeline editor access for the Q1 forecast review", TODAY)
    assert (a.kind, a.details["app"], a.details["role"]) == ("access", "salesforce", "Pipeline editor")
    h = rule_intake("my laptop battery is swelling, need a replacement", TODAY)
    assert (h.kind, h.details["item"]) == ("hardware", "laptop_std")
    lv = rule_intake("5 days earned leave from 12 Jan", TODAY)
    assert (lv.kind, lv.details["days"], lv.details["start"]) == ("leave", 5, "2027-01-12")


def test_routing_rules_and_segregation_of_duties():
    sf = route("access", {"app": "salesforce", "role": "Pipeline editor"})
    assert [s.role for s in sf] == ["Manager", "App owner"] and sf[0].state == "waiting"
    sap = route("access", {"app": "sap_fi", "role": "Approver"})
    assert [s.role for s in sap][-1] == "VP"
    # The app owner asking for their own app never approves themselves.
    owner = APPS["salesforce"]["owner"]
    steps = route("access", {"app": "salesforce", "role": "Pipeline editor"}, requester=owner)
    assert all(s.person != owner for s in steps)
    assert len({s.person for s in steps}) == len(steps)


def test_access_request_end_to_end_updates_tracker_in_place():
    c = Client("e2e")
    out = c.submit("I need Salesforce pipeline editor access for the Q1 forecast review")
    assert "REQ-1001" in out["reply"]
    track = c.surfaces["track"]
    assert c.data[track]["status"] == "In approval"
    c.press("track", "open_inbox")
    out = c.press("inbox", "approve", request_id="REQ-1001", actor="arjun", comment="ok for Q1")
    # One decision updates both the employee's tracker and the inbox, without new surfaces.
    assert all("updateDataModel" in m for m in out["messages"]) and len(out["messages"]) == 2
    assert [s["state"] for s in c.data[track]["steps"]][:2] == ["✅ Approved", "⏳ Waiting"]
    c.press("inbox", "switch_actor", actor=["kavya"])
    assert len(c.data[c.surfaces["inbox"]]["items"]) == 1
    out = c.press("inbox", "approve", request_id="REQ-1001", actor="kavya", comment="")
    assert c.data[track]["status"] == "Approved"
    assert "Access granted" in c.data[track]["timeline"][0]["what"]


def test_server_refuses_wrong_approver_self_approval_and_bare_reject():
    c = Client("sod")
    c.submit("I need Salesforce pipeline editor access for the Q1 forecast review")
    c.press("track", "open_inbox")
    assert "can't approve her own" in c.press("inbox", "approve", request_id="REQ-1001", actor="priya")["reply"]
    assert "waiting for Arjun" in c.press("inbox", "approve", request_id="REQ-1001", actor="kavya")["reply"]
    assert "comment" in c.press("inbox", "reject", request_id="REQ-1001", actor="arjun", comment="")["reply"]
    out = c.press("inbox", "reject", request_id="REQ-1001", actor="arjun", comment="Use the read-only role")
    assert c.data[c.surfaces["track"]]["status"] == "Rejected"
    assert "Rejected" in out["reply"]


def test_leave_balance_is_enforced_and_deducted():
    c = Client("leave")
    out = c.submit("20 days earned leave from 12 Jan")
    assert "12 days" in out["reply"] and "track" not in c.surfaces
    out = c.submit("5 days earned leave from 12 Jan for a family wedding")
    c.press("track", "open_inbox")
    c.press("inbox", "approve", request_id="REQ-1001", actor="arjun", comment="")
    assert "7 days of earned leave left" in c.data[c.surfaces["track"]]["timeline"][0]["what"]
    assert validate("leave", {"leave_type": "earned", "days": 8, "start": "2027-02-01"}, {"earned": 7}) != []


def test_stale_form_is_refused():
    c = Client("stale")
    c.say("my laptop battery is swelling, need a replacement")
    old = c.surfaces["form"]
    c.say("I need Salesforce pipeline editor access for the Q1 forecast review")
    c.surfaces["form"] = old
    assert "out of date" in c.press("form", "submit_request", form={})["reply"]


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


def test_llm_intake_drops_values_outside_the_directory():
    i = llm_intake(FakeLLM({"kind": "access", "app": "salesforce", "role": "God mode", "item": "", "leave_type": "",
                            "start": "", "days": 0}), "salesforce access please", TODAY)
    assert i.details.get("app") == "salesforce" and "role" not in i.details


def test_llm_failure_falls_back_to_rules():
    agent, s = ServiceRequestAgent(today=TODAY), Session(id="f")
    turn = agent.handle(s, FakeLLM(LLMError("timeout")), "5 days earned leave from 12 Jan", None, None)
    assert any("used rules instead" in n for n in turn.notes)
    assert s.validator.check(turn.messages) == []
    assert PEOPLE["priya"]["manager"] == "arjun"
