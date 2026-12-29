"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation
accepted every message, including per-task buttons in the List template."""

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
from agent import OnboardingPlanAgent  # noqa: E402
from intake import llm_joiner, rule_joiner  # noqa: E402
from onboarding import TODAY, add_workdays, earliest_safe_start, risks, schedule, template, workdays_between  # noqa: E402

MSG = "Ananya joins as a software engineer in Pune on 6 Jan"


class Client:
    def __init__(self, sid):
        self.c = TestClient(create_app(OnboardingPlanAgent(), HERE / "static"))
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


def test_working_days_skip_weekends_and_holidays():
    assert add_workdays(date(2026, 12, 31), 1) == date(2027, 1, 4)  # 1 Jan is a holiday, then the weekend
    assert workdays_between(date(2026, 12, 29), date(2027, 1, 6)) == 5


def test_schedule_respects_prerequisites_and_finds_late_tasks():
    tasks = template("engineer")
    schedule(tasks, date(2027, 1, 6))
    by = {t.id: t for t in tasks}
    assert by["email"].due <= by["access"].start_by and by["bgv"].due <= by["access"].start_by
    assert {t.id for t in risks(tasks)} == {"bgv", "laptop"}
    assert earliest_safe_start("engineer") == date(2027, 1, 11)


def test_role_templates_differ():
    eng, store = {t.id for t in template("engineer")}, {t.id for t in template("store")}
    assert "access" in eng and "pos" in store and "laptop" not in store and "safety" in store


def test_reader():
    j = rule_joiner(MSG, TODAY)
    assert (j.name, j.role, j.city, j.start) == ("Ananya", "engineer", "Pune", date(2027, 1, 6))


def test_plan_tasks_and_prerequisites():
    c = Client("p")
    out = c.say(MSG)
    assert "Already late" in out["reply"] and c.data["kpi"]["late"] == "2"
    assert "needs" in c.press("mark_done", task="access")["reply"]
    c.press("use_fallback", task="laptop")
    assert c.data["kpi"]["late"] == "1"
    assert "has no fallback" in c.press("use_fallback", task="email")["reply"]
    c.press("mark_done", task="email")
    assert next(x for x in c.data["cards"] if x["task"] == "email")["state"] == "✅ Done"


def test_moving_the_start_clears_late_tasks_and_keeps_done_ones():
    c = Client("m")
    c.say(MSG)
    c.press("mark_done", task="email")
    out = c.say("Move the start to 13 Jan")
    assert "Nothing is late" in out["reply"] and c.data["kpi"]["start"] == "Wed 13 Jan"
    assert next(x for x in c.data["cards"] if x["task"] == "email")["state"] == "✅ Done"
    c.press("move_start", start="2027-01-20")
    assert c.data["kpi"]["start"] == "Wed 20 Jan"


def test_welcome_note_is_a_draft():
    c = Client("w")
    c.say(MSG)
    assert c.data["welcome"].startswith("Hi Ananya") and "Pune" in c.data["welcome"]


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


def test_llm_reader_needs_the_date_in_the_text():
    j = llm_joiner(FakeLLM({"name": "Ananya", "role": "engineer", "city": "Pune", "start_as_written": "13 Jan"}), MSG, TODAY)
    assert j.start is None and j.role == "engineer"
    j = llm_joiner(FakeLLM({"name": "Ananya", "role": "engineer", "city": "Mumbai", "start_as_written": "6 Jan"}), MSG, TODAY)
    assert j.start == date(2027, 1, 6) and j.city == ""
    agent, s = OnboardingPlanAgent(), Session(id="f")
    turn = agent.handle(s, FakeLLM(LLMError("timeout")), MSG, None, None)
    assert any("rules instead" in n for n in turn.notes) and s.validator.check(turn.messages) == []
