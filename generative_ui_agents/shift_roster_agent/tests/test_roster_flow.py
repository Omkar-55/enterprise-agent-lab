"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation
accepted every message, including the in-place roster updates."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM, LLMError  # noqa: E402
from a2ui_kit.server import Session, create_app  # noqa: E402
from agent import ShiftRosterAgent  # noqa: E402
from intake import llm_change, rule_change  # noqa: E402
from roster import DAYS, SHIFTS, all_violations, empty_roster, gaps, needed, shifts_of, solve, staff, violations  # noqa: E402


class Client:
    def __init__(self, sid):
        self.c = TestClient(create_app(ShiftRosterAgent(), HERE / "static"))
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


def test_solver_never_breaks_labour_law_and_puts_a_lead_on_every_shift():
    people = staff()
    r = solve(people)
    assert not [m for k, m in all_violations(r, people) if k == "hard"]
    assert all(len(r[(d, s)]["lead"]) == 1 for d in DAYS for s in SHIFTS)
    total = sum(sum(needed(d, s).values()) for d in DAYS for s in SHIFTS)
    assert sum(g["short"] for g in gaps(r)) <= 0.05 * total


def test_rest_rule_and_weekly_hours():
    people = staff()
    r = empty_roster()
    r[("Mon", "E")]["picker"].append("john")
    r[("Tue", "M")]["picker"].append("john")
    assert any("rest" in m for k, m in violations(r, people, "john") if k == "hard")
    r = empty_roster()
    for d in DAYS:
        r[(d, "M")]["picker"].append("imran")
    msgs = [m for k, m in violations(r, people, "imran") if k == "hard"]
    assert any("56 h" in m for m in msgs) and any("no day off" in m for m in msgs)


def test_rule_intake():
    p = staff()
    c = rule_change("Sana is sick on Wednesday and Thursday", p)
    assert (c.person, c.days, c.available) == ("sana", ["Wed", "Thu"], False)
    c = rule_change("Asha unavailable Tuesday morning", p)
    assert (c.days, c.shift) == (["Tue"], "M")
    assert rule_change("John is off this weekend", p).days == ["Sat", "Sun"]
    assert rule_change("Vikram can work Sunday", p).available is True


def test_change_in_words_moves_few_shifts_and_updates_in_place():
    c = Client("w")
    c.say("build next week's roster")
    surface = c.surface
    out = c.say("Ravi can't work Friday")
    assert c.surface == surface and all("updateDataModel" in m for m in out["messages"])
    ravi = next(r for r in c.data["week"] if r["name"] == "Ravi")
    assert ravi["Fri"] == "✗"
    assert out["reply"].count(" on") <= 3  # repaired, not rebuilt


def test_availability_closes_a_gap():
    c = Client("g")
    c.say("build next week's roster")
    before = int(c.data["kpi"]["gaps"])
    c.say("Vikram can work Sunday")
    assert int(c.data["kpi"]["gaps"]) == before - 1


def test_manual_edit_rules_and_publish_gate():
    c = Client("e")
    c.say("build next week's roster")
    out = c.press("assign", edit={"person": ["deepak"], "day": ["Tue"], "shift": ["M"], "role": ["packer"], "reason": ""})
    assert "can't" in out["reply"] and "rest" in out["reply"]
    out = c.press("assign", edit={"person": ["john"], "day": ["Sun"], "shift": ["E"], "role": ["picker"], "reason": ""})
    assert "Add a reason" in out["reply"]
    out = c.press("assign", edit={"person": ["john"], "day": ["Sun"], "shift": ["E"], "role": ["picker"],
                                  "reason": "Swapped with Imran for a family event"})
    assert "Reason noted" in out["reply"]
    assert "Tick the box" in c.press("publish", ack=False)["reply"]
    c.press("publish", ack=True)
    assert c.data["status"] == "Published (demo)"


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


def test_llm_change_ignores_unknown_people_and_days():
    p = staff()
    c = llm_change(FakeLLM({"person": "Rahul", "days": ["Fri", "Funday"], "shift": "Q", "available": False}),
                   "Rahul can't come Friday", p)
    assert c.person == "" and c.days == ["Fri"] and c.shift == "*"


def test_llm_failure_falls_back_to_rules():
    agent, s = ShiftRosterAgent(), Session(id="f")
    llm = FakeLLM(LLMError("timeout"))
    agent.handle(s, llm, "build next week's roster", None, None)
    turn = agent.handle(s, llm, "Ravi can't work Friday", None, None)
    assert any("used rules instead" in n for n in turn.notes)
    assert ("Fri", "*") in s.state["people"]["ravi"].unavailable
    assert ("Fri", "M") not in shifts_of(s.state["roster"], "ravi")
