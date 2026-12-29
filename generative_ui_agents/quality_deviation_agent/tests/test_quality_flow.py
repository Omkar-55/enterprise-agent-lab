"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation
accepted every message, including the per-batch and per-action buttons."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM, LLMError  # noqa: E402
from a2ui_kit.server import Session, create_app  # noqa: E402
from agent import QualityDeviationAgent  # noqa: E402
from intake import llm_report, rule_report  # noqa: E402
from quality import NCR, NOW, allowed_dispositions, can_close, default_actions, suspect_batches  # noqa: E402

MSG = "Torque failures on line 3 brackets, 14 of 200 checked"


class Client:
    def __init__(self, sid="q"):
        self.c = TestClient(create_app(QualityDeviationAgent(), HERE / "static"))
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


def test_suspect_batches_run_from_the_last_passing_check():
    assert suspect_batches("BRK-220", "bolt torque", "Line 3", NOW) == ["B-2286", "B-2288", "B-2290", "B-2291"]
    assert suspect_batches("BRK-220", "bore diameter", "Line 3", NOW) == ["B-2291"]   # last good check at 13:00
    assert suspect_batches("HSG-118", "leak test", "Line 1", NOW) == ["B-2289"]


def test_severity_dispositions_and_containment_follow_the_control_plan():
    n = NCR("N", "BRK-220", "bolt torque", "Line 3", NOW, 14, 200, "")
    n.batches = suspect_batches(n.part, n.characteristic, n.line, NOW)
    assert n.severity == "Critical" and "use_as_is" not in allowed_dispositions(n)
    acts = default_actions(n)
    assert "B-2286" not in acts[0].text and any("Auto OEM North" in a.text for a in acts)  # shipped: tell the customer
    minor = NCR("M", "CVR-305", "paint adhesion", "Line 2", NOW, 3, 50, "")
    assert minor.severity == "Minor" and "use_as_is" in allowed_dispositions(minor)


def test_reading_reports():
    r = rule_report(MSG)
    assert (r.part, r.characteristic, r.line, r.defects, r.sample) == ("BRK-220", "bolt torque", "Line 3", 14, 200)
    r = rule_report("Leak test failures on pump housings, line 1, 6 out of 40")
    assert (r.part, r.characteristic, r.defects, r.sample) == ("HSG-118", "leak test", 6, 40)


class FakeLLM(LLM):
    def __init__(self, reply):
        super().__init__(provider="fake", model="scripted")
        self.reply = reply

    def complete_json(self, system, user, schema, **kw):
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_model_reading_is_grounded():
    raw = {"part": "BRK-220", "characteristic": "bolt torque", "line": "Line 3", "defects": 4, "sample": 200}
    r = llm_report(FakeLLM(raw), MSG)
    assert r.defects is None and r.sample == 200    # 4 isn't in the report
    raw = {"part": "HSG-118", "characteristic": "leak test", "line": "Line 3", "defects": 14, "sample": 200}
    assert llm_report(FakeLLM(raw), MSG).part == ""  # the report never mentions a pump housing
    agent, s = QualityDeviationAgent(), Session(id="f")
    turn = agent.handle(s, FakeLLM(LLMError("timeout")), MSG, None, None)
    assert any("rules instead" in n for n in turn.notes) and s.validator.check(turn.messages) == []


def test_flow_from_report_to_close():
    c = Client()
    out = c.say(MSG)
    assert "critical" in out["reply"] and "B-2286 has already shipped" in out["reply"]
    assert c.data["kpi"]["held"] == "4" and c.data["kpi"]["rate"] == "7.0%"
    assert "Not yet" in c.press("close")["reply"]
    assert "can't be used as they are" in c.press("dispose", batch="B-2291", how="use_as_is")["reply"]
    for bt in ("B-2286", "B-2288", "B-2290", "B-2291"):
        c.press("dispose", batch=bt, how="sort")
    out = c.press("root_cause", cause="Torque tool out of calibration")
    assert "Recalibrate" in out["reply"] or "recalibrate" in out["reply"]
    eff = next(a for a in c.data["actions"] if a["head"].startswith("**Effectiveness"))
    assert "after the corrective action" in c.press("done", action=eff["action"])["reply"]
    c.press("done", action="A1")
    c.press("done", action="A2")
    out = c.press("close")
    assert "customer hasn't been told" in out["reply"]
    c.press("customer_told")
    out = c.press("close")
    assert "closed" in out["reply"] and c.data["status"] == "Closed"
    assert "is closed" in c.press("done", action="A4")["reply"]


def test_minor_deviation_allows_use_as_is_with_concession_and_needs_no_customer_note():
    c = Client("m")
    c.say("Paint peeling on battery covers from line 2, 3 of 50 failed cross-hatch")
    assert c.data["kpi"]["severity"] == "Minor" and c.data["told"] == "Not needed"
    out = c.press("dispose", batch="B-2292", how="use_as_is")
    assert "written concession" in out["reply"]
    assert "no one to tell" in c.press("customer_told")["reply"]


def test_missing_details_and_stale_screens():
    c = Client("s")
    out = c.say("Something is wrong with the parts")
    assert "I need the part" in out["reply"]
    c.say(MSG)
    old = c.surface
    c.say("Leak test failures on pump housings, line 1, 6 out of 40")
    c.surface = old
    assert "out of date" in c.press("close")["reply"]
