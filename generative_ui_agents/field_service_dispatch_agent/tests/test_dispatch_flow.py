"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation
accepted every message, including the per-job buttons in the List template."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM, LLMError  # noqa: E402
from a2ui_kit.server import Session, create_app  # noqa: E402
from agent import FieldServiceDispatchAgent  # noqa: E402
from dispatch import Job, Stop, clone, diff, jobs, plan, sla, started, summary, techs, travel  # noqa: E402
from intake import llm_intent, rule_intent  # noqa: E402

ROSTER = {t.id: t.name for t in techs()}
P0 = "New P0 at 10:15: lift stuck at Prestige Tower, Hebbal, two people inside"


class Client:
    def __init__(self, sid="d"):
        self.c = TestClient(create_app(FieldServiceDispatchAgent(), HERE / "static"))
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


def test_plan_respects_skills_shifts_and_parts():
    ts, js = techs(), jobs()
    p = plan(ts, js)
    t = {x.id: x for x in ts}
    j = {x.id: x for x in js}
    for s in p.stops:
        assert j[s.job].skill in t[s.tech].skills and s.finish <= t[s.tech].shift_end
    by_tech = {}
    for s in sorted(p.stops, key=lambda s: s.arrive):
        assert s.arrive >= by_tech.get(s.tech, 0)  # one job at a time
        by_tech[s.tech] = s.finish
    compressor = next(s for s in p.stops if s.job == "WO-5101")
    assert compressor.depot  # no van carries a compressor
    assert summary(ts, js, p)["missed"] == 0


def test_replan_keeps_started_stops_and_reports_changes():
    ts, js = techs(), jobs()
    before = plan(ts, js)
    ts2 = clone(ts)
    next(t for t in ts2 if t.id == "ravi").on_shift = False
    after = plan(ts2, js)
    assert all(s.tech != "ravi" for s in after.stops)
    assert any("WO-5103 moves from ravi" in c for c in diff(before, after))
    fixed = started(after, 10 * 60)
    js2 = js + [Job("WO-9", "Prestige Tower", "T1", "Hebbal", "lift", "P0", 615, 60)]
    later = plan(ts2, js2, 615, fixed)
    for s in fixed:
        assert s in later.stops
    s = next(x for x in later.stops if x.job == "WO-9")
    assert s.arrive >= 615 and sla(js2[-1], s) == "ok"


def test_locked_job_that_cant_fit_is_unassigned_not_moved():
    ts, js = techs(), jobs()
    j = next(x for x in js if x.id == "WO-5106")
    j.locked_to = "sana"  # Sana has no fire-safety skill
    p = plan(ts, js)
    assert "WO-5106" in p.unassigned


def test_reading_dispatcher_messages():
    i = rule_intent(P0, ROSTER)
    assert (i.kind, i.customer, i.zone, i.skill, i.priority, i.at) == ("new_job", "Prestige Tower", "Hebbal", "lift",
                                                                       "P0", 615)
    assert rule_intent("Ravi is off sick today", ROSTER).tech == "ravi"
    assert rule_intent("Ravi is back", ROSTER).kind == "back"
    assert travel("Hebbal", "Whitefield") == travel("Whitefield", "Hebbal") == 50


class FakeLLM(LLM):
    def __init__(self, reply):
        super().__init__(provider="fake", model="scripted")
        self.reply = reply

    def complete_json(self, system, user, schema, **kw):
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_model_reading_is_grounded():
    raw = {"kind": "new_job", "technician_first_name": "", "customer": "Royal Towers", "zone": "Hebbal", "skill": "lift",
           "priority": "P0", "time_as_written": "10:15", "problem": "lift stuck"}
    i = llm_intent(FakeLLM(raw), P0, ROSTER)
    assert i.customer == "" and i.zone == "Hebbal" and i.at == 615  # invented customer dropped
    raw = {**raw, "kind": "off", "technician_first_name": "Kiran"}
    assert llm_intent(FakeLLM(raw), "Kiran is off", ROSTER).kind == ""  # not on the roster
    agent, s = FieldServiceDispatchAgent(), Session(id="f")
    turn = agent.handle(s, FakeLLM(LLMError("timeout")), "Plan today", None, None)
    assert any("rules instead" in n for n in turn.notes) and s.validator.check(turn.messages) == []


def test_flow_sick_then_emergency_then_override():
    c = Client()
    c.say("Plan today")
    assert c.data["status"] == "On track" and c.data["kpi"]["jobs"] == "10"
    out = c.say("Ravi is off sick today")
    assert "4 changes" in out["reply"] and c.data["kpi"]["on_shift"] == "5"
    assert any("off today" in t["head"] for t in c.data["board"])
    out = c.say(P0)
    assert out["reply"].startswith("WO-5111: Farah Khan arrives at Prestige Tower at 10:40")
    assert "10:15" in c.data["title"]
    out = c.press("next_tech", job="WO-5111")
    assert "Joseph" in out["reply"] and "misses the WO-5111 SLA" in out["reply"]
    assert c.data["status"] == "Needs attention"
    out = c.press("unlock", job="WO-5111")
    assert "Farah" in out["reply"] and c.data["status"] == "On track"
    assert "already started" in c.press("next_tech", job="WO-5106")["reply"]


def test_events_before_a_plan_build_the_board_first_and_drafts_stay_drafts():
    c = Client("e")
    out = c.say("Ravi is off sick today")
    assert any("createSurface" in m for m in out["messages"]) and c.data["kpi"]["on_shift"] == "5"
    out = c.press("schedules")
    assert "Nothing is sent" in out["reply"] and len(c.data["drafts"]) == 5
    assert all(d["text"].startswith("**To ") for d in c.data["drafts"])


def test_stale_board_and_unknown_jobs_are_refused():
    c = Client("s")
    c.say("Plan today")
    assert "isn't on the board" in c.press("next_tech", job="WO-0000")["reply"]
    old = c.surface
    c.say("Plan today")
    c.surface = old
    assert "out of date" in c.press("schedules")["reply"]
