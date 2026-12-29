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
from agent import PrivacyRequestAgent  # noqa: E402
from intake import llm_ask, rule_ask  # noqa: E402
from privacy import REQUESTS, plan, redact  # noqa: E402


class Client:
    def __init__(self, sid="t"):
        self.c = TestClient(create_app(PrivacyRequestAgent(), HERE / "static"))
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


def test_redaction_removes_other_people_and_keeps_the_requester():
    r = REQUESTS["R-1042"]
    after, found = redact(r.records[2].text, r)
    assert "Rahul Verma" not in after and "rahul.v@example.org" not in after and "99001 22334" not in after
    assert "Priya Raman" in after and "+91 98450 11223" in after
    assert set(found) == {"a name (Rahul…)", "an email address", "a phone number"}
    after, found = redact(r.records[3].text, r)
    assert "priya.raman@example.com" in after and "Sunita" not in after


def test_deletion_plan_keeps_what_the_law_or_a_dispute_requires():
    rows = {x["system"]: x for x in plan(REQUESTS["R-1043"])}
    assert rows["Customer profile (CRM)"]["action"] == "Delete"
    assert rows["Orders and invoices"]["action"] == "Keep, restrict use" and "8 years" in rows["Orders and invoices"]["why"]
    assert rows["Support tickets"]["action"] == "Keep (legal hold)" and "chargeback" in rows["Support tickets"]["why"]
    assert rows["Marketing email"]["action"] == "Delete, keep on suppression list"
    assert rows["Call recordings"]["action"] == "Let expire"


def test_reading_requests():
    assert (rule_ask("Open R-1042").request, rule_ask("Open R-1042").intent) == ("R-1042", "open")
    assert rule_ask("What did Arjun ask for?").request == "R-1043"
    assert rule_ask("Open the deletion request").request == "R-1043"
    assert rule_ask("What's due this week?").intent == "list"
    assert rule_ask("Open R-9999").intent == ""

    class Fake(LLM):
        def __init__(self):
            super().__init__(provider="fake", model="scripted")

        def complete_json(self, system, user, schema, **kw):
            return {"request": "R-7777", "intent": "open"}

    assert llm_ask(Fake(), "open the one from yesterday").intent == ""  # can't name a request that doesn't exist


def test_access_request_needs_redaction_review_before_approval():
    c = Client()
    assert "nearest deadline first" in c.say("What's due?")["reply"]
    out = c.say("Open Priya's access request")
    assert out["reply"].startswith("**R-1042**, access request from Priya Raman, due 09 Jan (11 days left)")
    assert c.data["status"] == "Review redactions" and c.data["kpi"]["k3_value"] == "2 records"
    assert c.press("approve")["reply"].startswith("Not yet: review the redactions")
    c.press("reviewed")
    assert c.data["status"] == "Ready to approve"
    assert c.press("approve")["reply"].startswith("Approved the response pack for R-1042. Nothing has been deleted or sent")
    assert c.data["status"] == "Approved: drafts ready, nothing sent" and "draft, not sent" in c.data["draft"]
    held = c.say("Open R-1042 except the analytics")["reply"]
    assert held.startswith("I haven't opened anything") and '"except"' in held


def test_unverified_and_deletion_requests():
    c = Client()
    c.say("Open R-1044")
    assert c.data["status"] == "Waiting on identity"
    assert "neha.kapoor@example.com" in c.data["draft"] and "isn't the address on your account" in c.data["draft"]
    assert c.press("approve")["reply"].startswith("Not yet: identity isn't confirmed")
    assert "confirmed the code" in c.press("verify")["reply"]
    assert c.data["status"] == "Ready to approve" and "copy of the personal data" in c.data["draft"]

    c.press("open", id="R-1043")
    assert c.data["kpi"]["k3_value"] == "3 / 3" and "open dispute" in c.data["draft"] and "suppression list" in c.data["draft"]
    assert c.press("approve", confirm="delete")["reply"].startswith("Type **DELETE R-1043**")
    assert c.press("approve", confirm="DELETE R-1043")["reply"].startswith("Approved the deletion plan")
    c.press("open", id="R-1042")
    assert c.data["status"] == "Review redactions"  # each request keeps its own state
