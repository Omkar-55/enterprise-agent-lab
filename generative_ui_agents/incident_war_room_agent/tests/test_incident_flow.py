"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation
accepted every message, including updates to surfaces already on screen."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

import comms  # noqa: E402
from a2ui_kit.llm import LLM, LLMError  # noqa: E402
from a2ui_kit.server import create_app  # noqa: E402
from agent import CONFIRM, IncidentWarRoomAgent  # noqa: E402
from incidents import correlate, error_rate, severity, visible_alerts  # noqa: E402


class Client:
    def __init__(self, sid):
        self.c = TestClient(create_app(IncidentWarRoomAgent(), HERE / "static"))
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

    def room(self):
        return self.data[self.surfaces["room"]]

    def open_incident(self):
        self.say("show alerts")
        payments = next(c for c in self.data[self.surfaces["triage"]]["clusters"] if "payments" in c["headline"])
        return self.press("triage", "declare", cluster_id=payments["id"])


def test_correlation_keeps_unrelated_alerts_apart_and_finds_the_deploy():
    clusters = correlate(visible_alerts(22, None))
    by_suspect = {c.suspect: c for c in clusters}
    assert by_suspect["payments-gateway"].services == ["checkout-api", "mobile-app", "payments-gateway"]
    assert any("v2.14" in e for e in by_suspect["payments-gateway"].evidence)
    assert {"search-api", "inventory-sync"} <= set(by_suspect)


def test_severity_escalates_without_a_fix_and_recovers_after_rollback():
    pay = lambda m, rb: next(c for c in correlate(visible_alerts(m, rb)) if c.suspect == "payments-gateway")  # noqa: E731
    assert severity(pay(9, None), 9, None)[0] == "SEV2"
    assert severity(pay(24, None), 24, None)[0] == "SEV1"
    assert error_rate(30, 14) < 1.0 and error_rate(30, None) >= 10


def test_low_severity_gets_a_ticket_not_a_war_room():
    c = Client("t")
    c.say("show alerts")
    search = next(x for x in c.data[c.surfaces["triage"]]["clusters"] if "search-api" in x["headline"])
    out = c.press("triage", "declare", cluster_id=search["id"])
    assert "Search team" in out["reply"] and "room" not in c.surfaces


def test_full_incident_rollback_comms_resolve_postmortem():
    c = Client("full")
    out = c.open_incident()
    assert "SEV2" in out["reply"]
    steps = {s["step"]: s["state"] for s in c.room()["steps"]}
    assert steps["Compare against the last deploy"] == "✅ Done"  # the agent ran the read-only checks
    assert "Type" in c.press("room", "rollback", confirm="rollback")["reply"]  # server re-checks the typed text
    c.press("room", "rollback", confirm=CONFIRM)
    assert c.room()["stage"] == "Identified"
    c.press("room", "draft_update", stage=["Identified"])
    assert "found the problem" in c.room()["comms"]["draft"]
    c.press("room", "publish_update", comms=c.room()["comms"])
    assert "Not yet" in c.press("room", "resolve", owner="Ananya")["reply"]
    for _ in range(3):
        out = c.press("room", "advance")
    assert "verified" in out["reply"]
    out = c.press("room", "resolve", owner="Ananya")
    pm = c.data[c.surfaces["postmortem"]]
    assert pm["kpi"]["mitigate"] == "4 min" and len(pm["actions"]) >= 3
    assert any(m.get("deleteSurface") for m in out["messages"])


def test_waiting_turns_it_into_sev1_and_the_timeline_shows_it():
    c = Client("wait")
    c.open_incident()
    for _ in range(3):
        c.press("room", "advance")
    assert c.room()["kpi"]["sev"] == "SEV1"
    assert any("SEV2 → SEV1" in t["what"] for t in c.room()["timeline"])
    assert not any("inventory-sync" in t["what"] for t in c.room()["timeline"])  # unrelated alert stays out


def test_status_page_guards():
    c = Client("comms")
    c.open_incident()
    assert "run the rollback first" in c.press("room", "draft_update", stage=["Monitoring"])["reply"]
    assert "Resolve the incident" in c.press("room", "draft_update", stage=["Resolved"])["reply"]
    edited = {"stage": ["Investigating"], "draft": "Payments are failing. Fixed within the hour."}
    assert "Take out" in c.press("room", "publish_update", comms=edited)["reply"]


def test_impact_filter():
    assert comms.safe_impact("Some customers can't pay by card right now.")
    assert not comms.safe_impact("Card payments will be back in 20 minutes.")
    assert not comms.safe_impact("A bad deploy broke card payments.")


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


def test_llm_impact_paths():
    svcs = ["checkout-api", "payments-gateway"]
    assert comms.llm_impact(FakeLLM({"impact": "Some customers can't check out by card."}), svcs,
                            "Investigating", "SEV2")[1] == "model"
    text, src = comms.llm_impact(FakeLLM({"impact": "We expect a fix within 15 minutes."}), svcs, "Investigating", "SEV2")
    assert "filter" in src and "15" not in text
    assert "failed" in comms.llm_impact(FakeLLM(LLMError("timeout")), svcs, "Investigating", "SEV2")[1]


def test_scenario_eval_and_caller_deploy_edge_case():
    import eval_scenarios as ev
    results = {sc["id"]: ev.check(sc)[0] for sc in ev.load()}
    assert sum(results.values()) >= 11  # S11 (two sibling dependencies failing together) is a known limit
    for sid in ("S01", "S03", "S06", "S09", "S12"):
        assert results[sid], sid
    alerts = [{"id": "a", "service": "payments-gateway", "minute": 10, "signal": "errors", "text": "", "state": "firing"},
              {"id": "b", "service": "checkout-api", "minute": 11, "signal": "errors", "text": "", "state": "firing"}]
    c = correlate(alerts, deploys=[{"service": "checkout-api", "minute": 0, "version": "v9", "previous": "v8",
                                    "change": "x"}])[0]
    assert c.suspect == "payments-gateway" and any("less likely" in e for e in c.evidence)
