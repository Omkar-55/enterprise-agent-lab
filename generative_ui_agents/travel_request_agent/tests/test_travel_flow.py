"""Mock-mode tests. A 200 from /api/turn means a2ui-core STRICT validation
accepted every message, including the per-option Choose buttons."""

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
from agent import TravelRequestAgent  # noqa: E402
from intake import llm_request, rule_request  # noqa: E402
from policy import TODAY, Trip, allowed_cabin, approvers, can_submit, check_hotel, flights, lines  # noqa: E402

MSG = "Mumbai 12-14 Jan for a client workshop, morning flights"


class Client:
    def __init__(self, sid="t"):
        self.c = TestClient(create_app(TravelRequestAgent(), HERE / "static"))
        self.sid, self.surface, self.data = sid, None, None
        self.form = {}

    def say(self, text):
        return self._post({"message": text})

    def press(self, name, **context):
        dm = dict(self.data or {})
        dm["form"] = {**(dm.get("form") or {}), **self.form}
        return self._post({"action": {"version": "1.0", "action": {
            "name": name, "surfaceId": self.surface, "sourceComponentId": name,
            "timestamp": "2026-12-29T10:00:00Z", "context": context}}, "dataModel": dm})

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


def card(c, leg, depart):
    key = {"out": "out", "back": "back"}[leg]
    return next(x for x in c.data[key] if x["head"].startswith(f"**{depart}"))


def test_cabin_rules_by_grade_and_flight_length():
    assert allowed_cabin("ananya", "London") == "economy"
    assert allowed_cabin("rohit", "London") == "premium"
    assert allowed_cabin("meera", "London") == "business"
    assert allowed_cabin("meera", "Singapore") == "economy"  # 4.5 hours is too short for business


def test_lowest_logical_fare_hotel_caps_and_notice():
    t = Trip("ananya", "Mumbai", date(2027, 1, 12), date(2027, 1, 14), "workshop")
    from policy import check_flight
    opts = flights(t, "out")
    status = {f.depart: check_flight(t, f, opts)["status"] for f in opts if f.cabin == "economy"}
    assert status["08:45"] == "reason" and status["06:10"] == "ok"
    assert check_hotel(t, 8200)["status"] == "ok"
    assert check_hotel(t, 11800)["status"] == "reason"
    assert check_hotel(t, 24500)["status"] == "blocked"  # over 1.5x the 9,000 cap
    short = Trip("meera", "London", date(2027, 1, 6), date(2027, 1, 10), "summit")
    assert lines(short)[0]["status"] == "reason"  # 8 days ahead, 14 needed for international


def test_approvers_add_travel_desk_and_head_when_needed():
    t = Trip("rohit", "London", date(2027, 1, 20), date(2027, 1, 24), "summit")
    t.flight_out, t.flight_back, t.hotel = "out-1-p", "back-1-p", "Canary Wharf Lodge"
    roles = [a["role"] for a in approvers(t)]
    assert roles == ["Manager", "Travel desk", "Department head"]
    local = Trip("ananya", "Hyderabad", date(2027, 1, 12), date(2027, 1, 12), "audit")
    assert [a["role"] for a in approvers(local)] == ["Manager"]


def test_reading_requests_with_rules():
    r = rule_request("London for Meera from 6 Jan to 10 Jan for the partner summit", TODAY)
    assert (r.traveller, r.city, r.out, r.back, r.purpose) == ("meera", "London", date(2027, 1, 6),
                                                               date(2027, 1, 10), "partner summit")
    r = rule_request("Delhi on 3 Jan for an audit", TODAY)
    assert r.out == r.back == date(2027, 1, 3)


class Scripted(LLM):
    def __init__(self, out):
        super().__init__(provider="fake", model="scripted")
        self.out = out

    def complete_json(self, system, user, schema, **kw):
        if isinstance(self.out, Exception):
            raise self.out
        return self.out


def test_model_reading_is_grounded():
    raw = {"city": "Singapore", "out_as_written": "20 Jan", "back_as_written": "23 Jan", "traveller_first_name": "arjun",
           "purpose": "secret merger talks", "prefer": "evening"}
    r = llm_request(Scripted(raw), "Mumbai 20-23 Jan for a customer demo", TODAY)
    assert r.city == ""                 # Singapore isn't in the message
    assert r.traveller == "ananya"      # arjun isn't in the directory, and isn't in the message
    assert r.purpose == "customer demo"  # invented purpose dropped for what the message says
    assert r.out == date(2027, 1, 20)
    agent = TravelRequestAgent()
    turn = agent.handle(Session(id="s"), Scripted(LLMError("down")), MSG, None, None)
    assert turn.notes and "rules instead" in turn.notes[0] and turn.messages


def test_flow_exception_needs_reason_then_submits():
    c = Client()
    c.say(MSG)
    assert c.data["status"] == "Draft"
    c.press("choose", **{k: card(c, "out", "08:45")[k] for k in ("leg", "id")})   # pricier than the 06:10
    c.press("choose", **{k: card(c, "back", "18:20")[k] for k in ("leg", "id")})
    out = c.press("submit")
    assert "Hotel: not chosen" in out["reply"]
    hotel = next(h for h in c.data["hotels"] if h["id"] == "Harbour Inn BKC")
    c.press("choose", leg="hotel", id=hotel["id"])
    out = c.press("submit")
    assert "Add a reason for outbound flight" in out["reply"]
    c.form = {"reason": "Workshop starts at 10:00; the 06:10 lands too early for check-in and the 13:30 is too late."}
    out = c.press("submit")
    assert "Submitted TR-2702" in out["reply"] and "Vikram Shah" in out["reply"]
    assert c.data["status"] == "Submitted" and "nothing is booked" in c.data["headline"]
    out = c.press("choose", **{k: card(c, "out", "06:10")[k] for k in ("leg", "id")})
    assert "already with the approvers" in out["reply"]


def test_blocked_options_and_stale_screens_are_refused():
    c = Client("b")
    c.say(MSG)
    out = c.press("choose", leg="hotel", id="The Marine Palace")
    assert "can't add The Marine Palace" in out["reply"]
    out = c.press("choose", leg="out", id="out-0-b")   # a business fare that was never offered
    assert "isn't one of the options" in out["reply"]
    old = c.surface
    c.say("Delhi 18-19 Jan for a vendor audit")
    c.surface = old
    assert "out of date" in c.press("submit")["reply"]


def test_can_submit_lists_every_problem():
    t = Trip("ananya", "Mumbai", date(2027, 1, 2), date(2027, 1, 3), "")
    probs = can_submit(t)
    assert any("Outbound" in p for p in probs) and any("Purpose" in p for p in probs)
    assert any("booking notice" in p for p in probs)
