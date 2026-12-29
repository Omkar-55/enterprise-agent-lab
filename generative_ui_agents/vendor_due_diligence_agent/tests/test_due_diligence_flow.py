"""Mock-mode tests. Every turn and every streamed piece of evidence goes through
a2ui-core STRICT validation; a 200 or a streamed event means it passed."""

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM  # noqa: E402
from a2ui_kit.server import create_app  # noqa: E402
from agent import VendorDueDiligenceAgent  # noqa: E402
from checks import CHECKS, assess, kestrel, northbay, schedule  # noqa: E402
from intake import llm_document, rule_document  # noqa: E402

NOTE = "Listed person born 1961, director born 1988; different middle name"


class Client:
    def __init__(self, sid="t"):
        self.c = TestClient(create_app(VendorDueDiligenceAgent(delay=0), HERE / "static"))
        self.sid, self.surface, self.data, self.replies = sid, None, None, []

    def _apply(self, out):
        for m in out.get("messages") or []:
            if "createSurface" in m:
                self.surface, self.data = m["createSurface"]["surfaceId"], m["createSurface"]["dataModel"]
            if "updateDataModel" in m:
                self.data = m["updateDataModel"]["value"]
        if out.get("reply"):
            self.replies.append(out["reply"])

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
        self._apply(out)
        return out

    def listen(self, pause_after=None):
        events = []
        with self.c.stream("GET", f"/api/stream?sessionId={self.sid}") as r:
            assert r.status_code == 200
            for line in r.iter_lines():
                if not line.startswith("data: "):
                    continue
                ev = json.loads(line[6:])
                assert "error" not in ev, ev
                events.append(ev)
                if ev.get("done"):
                    break
                self._apply(ev)
                if pause_after and len(events) == pause_after:
                    self.press("pause")
        return events


def test_evidence_order_runs_three_checks_at_a_time():
    order = [e.check for e in schedule(kestrel())]
    assert len(order) == 18 and order[:3] == ["registry", "tax", "owners"]
    assert "sanctions" not in order[:6]  # the fourth check starts only when one of the first three finishes
    assert set(order) == {k for k, _ in CHECKS}


def test_risk_rules():
    v = kestrel()
    found = schedule(v)
    assert assess(v, found, {}, True)["recommendation"] == "Waiting on you"
    assert assess(v, found, {"sanctions": "confirmed"}, True)["recommendation"] == "Reject"
    a = assess(v, found, {"sanctions": "cleared"}, True)
    assert a["recommendation"] == "Don't approve yet" and a["high_open"] == 2  # SOC 2 and DPA missing on a high-risk vendor
    n = northbay()
    a = assess(n, schedule(n), {}, True)
    assert n.tier == "Medium" and a["recommendation"] == "Approve with conditions" and a["conditions"] == ["Ask for the 2025 pollution board clearance"]


def test_reading_documents():
    assert rule_document("SOC 2 Type II report received, valid until Sep 2027").check == "security"
    assert "Type II" in rule_document("We got their SOC 2 Type I report").problem
    assert rule_document("The DPA was signed today").check == "privacy"
    assert "below" in rule_document("Cyber cover raised to ₹3 crore").problem
    assert rule_document("Cyber cover raised to ₹5 crore").problem == ""
    assert rule_document("They sent a nice brochure").check == ""
    # A promise, a draft or a "not yet" never resolves a finding
    for promise in ("The vendor says the DPA will be signed next week", "Draft DPA shared for review",
                    "We have not received the SOC 2 report", "SOC2 type 1 is all they have"):
        assert rule_document(promise).problem, promise
    assert rule_document("Got the ISO/IEC 27001:2022 certificate").check == "security"


class FakeLLM(LLM):
    def __init__(self, out):
        super().__init__(provider="fake", model="scripted")
        self.out = out

    def complete_json(self, system, user, schema, **kw):
        return self.out


def test_a_model_cannot_name_a_document_the_message_doesnt():
    assert llm_document(FakeLLM({"check": "security"}), "They sent a nice brochure").check == ""
    assert llm_document(FakeLLM({"check": "privacy"}), "The data processing agreement is signed").check == "privacy"
    assert llm_document(FakeLLM({"check": "insurance"}), "Cyber insurance is now ₹2 crore").problem  # amount still checked in code


def test_kestrel_end_to_end_with_a_match_and_documents():
    c = Client()
    out = c.say("Run due diligence on Kestrel Analytics")
    assert out["stream"] is True and c.data["kpi"]["evidence"] == "0 of 18"
    # A document before its check has reported is held and applied later
    assert "hasn't reported yet" in c.say("SOC 2 Type II report received, valid until Sep 2027")["reply"]
    held = c.say("Signed DPA received, but the annex on data transfers is blank")["reply"]
    assert held.startswith("I haven't changed anything") and '"but"' in held

    events = c.listen(pause_after=5)
    paused = next(e for e in events if e.get("reply", "").startswith("Paused with"))
    assert c.data["status"] == "Paused" and paused
    assert c.press("resume")["stream"] is True
    c.listen()
    assert any(r.startswith("⚑ Possible sanctions match") for r in c.replies)
    assert c.replies[-1].startswith("All ten checks are in. Waiting on you")
    assert c.data["kpi"]["checks"] == "9 of 10" and c.data["has_flags"] is True
    assert any(e["head"].startswith("**Information security** · resolved: SOC 2") for e in c.data["evidence"])

    assert c.press("clear_match", note="no")["reply"].startswith("Write why")
    reply = c.press("clear_match", note=NOTE)["reply"]
    assert reply.startswith("Cleared") and "Don't approve yet" not in reply  # SOC 2 already resolved
    assert c.data["flags"] == [] and c.data["kpi"]["rec"] == "Approve with conditions"
    assert "below" in c.say("Cyber cover raised to ₹3 crore")["reply"]
    assert "isn't in hand yet" in c.say("The vendor says the DPA will be signed next week")["reply"]
    c.say("The DPA was signed today")
    c.say("Cyber cover raised to ₹5 crore")
    assert c.data["conditions"] == [{"line": "- Ask for audited accounts each year"}]
    s = c.data["summary"]
    assert "draft for procurement, not sent" in s and NOTE in s and "the reviewer's word; file the document" in s
    assert c.press("confirm_match")["reply"] == "There's no open match to decide."


def test_confirmed_match_rejects_and_other_guards():
    c = Client("r")
    assert c.say("hello")["reply"].startswith("Which vendor?")
    c.say("Run due diligence on Kestrel Analytics")
    assert c.press("resume")["reply"] == "It's already running."
    c.listen()
    assert c.press("confirm_match")["reply"].startswith("Confirmed. The recommendation is now Reject")
    assert c.data["kpi"]["rec"] == "Reject"
    old = c.surface
    c.say("Run due diligence on Northbay Metals")
    assert "no open finding" in c.say("SOC 2 Type II report received")["reply"]
    c.listen()
    assert c.replies[-1].startswith("All ten checks are in. Approve with conditions")
    c.say("Got the 2025 pollution board clearance")
    assert c.data["kpi"]["rec"] == "Approve"
    c.surface = old
    assert c.press("pause")["reply"] == "That due-diligence screen is out of date."
