"""End-to-end flow in mock mode. Every response has already passed the
official a2ui-core STRICT validator inside the server, so a 200 here also means
the UI is protocol-valid."""

import os
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"
os.environ["UI_MODE"] = "compiled"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.server import create_app  # noqa: E402
from agent import ClaimsIntakeAgent  # noqa: E402
from planner import rule_plan  # noqa: E402

TODAY = date(2026, 12, 27)


def client():
    return TestClient(create_app(ClaimsIntakeAgent(today=TODAY), HERE / "static"))


def action(name, surface, context=None):
    return {"version": "1.0", "action": {"name": name, "surfaceId": surface, "sourceComponentId": "x",
                                         "timestamp": "2026-12-27T10:00:00Z", "context": context or {}}}


def surface_of(msgs, kind="createSurface"):
    return next(m[kind] for m in msgs if kind in m)


def test_rule_plan_motor():
    p = rule_plan("Someone rear-ended my car at Silk Board junction yesterday evening. No one was hurt. "
                  "Policy MTR-2291-4410, car KA05MN4821. Repair estimate around Rs 38,000.", TODAY)
    assert p.claim_type == "motor"
    assert p.answers["incident_date"] == "2026-12-26"
    assert p.answers["policy_number"] == "MTR-2291-4410"
    assert p.answers["vehicle_registration"] == "KA05MN4821"
    assert p.answers["injuries"] == "no"
    assert p.answers["third_party_involved"] == "yes"
    assert p.answers["estimated_cost"] == "38000"
    assert "Silk Board" in p.answers["incident_location"]


def test_rule_plan_types():
    assert rule_plan("Father admitted to Manipal Hospital on 20 Dec, cashless please", TODAY).claim_type == "health"
    assert rule_plan("Burglary at our flat, laptop stolen, loss 1.8 lakh", TODAY).answers["estimated_cost"] == "180000"
    assert rule_plan("Airline lost my baggage yesterday", TODAY).answers["issue_type"] == "baggage"


def test_full_motor_flow():
    c = client()
    sid = "s1"
    r = c.post("/api/turn", json={"sessionId": sid, "message":
               "Someone rear-ended my car at Silk Board junction yesterday. No one was hurt. "
               "Policy MTR-2291-4410, car KA05MN4821. Repair estimate Rs 38,000."})
    assert r.status_code == 200, r.text
    body = r.json()
    form = surface_of(body["messages"])
    assert form["dataModel"]["claim"]["policy_number"] == "MTR-2291-4410"
    assert form["dataModel"]["claim"]["injuries"] == ["no"]
    ids = {c["id"] for c in form["components"]}
    assert {"root", "submit", "f_vehicle_registration", "f_estimated_cost"} <= ids
    assert "f_injury_details" not in ids  # conditional field hidden when no injuries

    # Customer completes the form in the browser and presses "Review claim".
    claim = dict(form["dataModel"]["claim"])
    claim.update(contact_phone="9876543210", vehicle_drivable=["yes"], police_report_number="FIR-118/2026")
    r = c.post("/api/turn", json={"sessionId": sid, "action": action("submit_details", form["surfaceId"], {"claim": claim})})
    assert r.status_code == 200, r.text
    msgs = r.json()["messages"]
    assert {"deleteSurface": {"surfaceId": form["surfaceId"]}, "version": "1.0"} in msgs
    review = surface_of(msgs)
    badge = next(c for c in review["components"] if c["id"] == "badge")
    assert badge["label"] == "Fast-track"
    assert review["dataModel"]["review"]["consent"] is False

    r = c.post("/api/turn", json={"sessionId": sid, "action": action("file_claim", review["surfaceId"])})
    assert r.status_code == 200, r.text
    assert "CLM-261227-" in r.json()["reply"]


def test_injury_adds_follow_up_field():
    c = client()
    r = c.post("/api/turn", json={"sessionId": "s2", "message": "Car accident today at Hebbal flyover, policy MTR-1234-5678"})
    form = surface_of(r.json()["messages"])
    claim = dict(form["dataModel"]["claim"])
    claim.update(injuries=["yes"], third_party_involved=["no"], vehicle_drivable=["no"], contact_phone="9876543210",
                 vehicle_registration="KA01AB1234", estimated_cost=20000, incident_location="Hebbal")
    r = c.post("/api/turn", json={"sessionId": "s2", "action": action("submit_details", form["surfaceId"], {"claim": claim})})
    assert r.status_code == 200, r.text
    new_form = surface_of(r.json()["messages"])
    assert "f_injury_details" in {c["id"] for c in new_form["components"]}
    assert "injured" in r.json()["reply"]


def test_large_amount_needs_adjuster_and_edit_roundtrip():
    c = client()
    r = c.post("/api/turn", json={"sessionId": "s3", "message": "Burglary at our flat in Indiranagar 2 days ago, loss 1.8 lakh"})
    form = surface_of(r.json()["messages"])
    assert form["dataModel"]["claim"]["peril"] == ["theft"]
    claim = dict(form["dataModel"]["claim"])
    claim.update(policy_number="HOM-4410-22", contact_phone="9123456780", items_damaged="Laptop, jewellery",
                 police_report_number="FIR-9/2026")
    r = c.post("/api/turn", json={"sessionId": "s3", "action": action("submit_details", form["surfaceId"], {"claim": claim})})
    review = surface_of(r.json()["messages"])
    assert next(c for c in review["components"] if c["id"] == "badge")["label"] == "Needs adjuster review"
    r = c.post("/api/turn", json={"sessionId": "s3", "action": action("edit_details", review["surfaceId"])})
    again = surface_of(r.json()["messages"])
    assert again["dataModel"]["claim"]["items_damaged"] == "Laptop, jewellery"


def test_stale_surface_is_rejected():
    c = client()
    r = c.post("/api/turn", json={"sessionId": "s4", "message": "car hit a pole today"})
    old = surface_of(r.json()["messages"])["surfaceId"]
    c.post("/api/turn", json={"sessionId": "s4", "message": "also the policy is MTR-1111-2222"})
    r = c.post("/api/turn", json={"sessionId": "s4", "action": action("file_claim", old)})
    assert r.json()["messages"] == []
    assert "out of date" in r.json()["reply"]


def test_future_date_rejected():
    c = client()
    r = c.post("/api/turn", json={"sessionId": "s5", "message": "trip baggage lost"})
    form = surface_of(r.json()["messages"])
    claim = {k: (v or "x") for k, v in form["dataModel"]["claim"].items()}
    claim.update(incident_date="2027-01-05", issue_type=["baggage"], estimated_cost=5000,
                 contact_phone="9876543210", policy_number="TRV-7781-02")
    r = c.post("/api/turn", json={"sessionId": "s5", "action": action("submit_details", form["surfaceId"], {"claim": claim})})
    assert "future" in r.json()["reply"]


def test_scenario_eval_dev_set_and_heldout_floor():
    import eval_intake as ev
    from a2ui_kit import evals
    dev = evals.run(evals.load(ev.HERE / "eval" / "cases.jsonl"), ev.rules)
    assert dev["passed"] == dev["n"], dev["misses"]
    held = evals.run(evals.load(ev.HERE / "eval" / "test.jsonl"), ev.rules)
    assert held["fields"] >= 0.9  # the rules only generalise so far; see the README


def test_a_greeting_asks_what_happened_instead_of_opening_an_empty_claim():
    c = TestClient(create_app(ClaimsIntakeAgent(), HERE / "static"))
    out = c.post("/api/turn", json={"sessionId": "hi", "message": "hello"}).json()
    assert out["messages"] == [] and out["reply"].startswith("Tell me what happened")
