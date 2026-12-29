import os

os.environ["AGENT_MODE"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from app.brains import dims, rupees, speech_digits, weight_kg  # noqa: E402
from evals.run_evals import run  # noqa: E402


def test_server_call():
    c = TestClient(server.app)
    assert len(c.get("/api/config").json()["customers"]) == 2
    cid = c.post("/api/calls", json={}).json()["call_id"]
    r = c.post(f"/api/calls/{cid}/say", json={"text": "I want to send a power bank to Delhi"}).json()
    assert "can't carry" in r["reply"] and r["record"]["refused"]


def test_spoken_numbers():
    assert speech_digits("four zero zero zero zero one") == "400001" and speech_digits("four double zero zero zero one") == "400001"
    assert "dx4402" in speech_digits("track dx four four zero two")
    assert weight_kg("about 2 kilos") == 2 and weight_kg("500 grams") == 0.5 and weight_kg("half a kilo") == 0.5
    assert dims("40 by 30 by 20") == (40, 30, 20) and rupees("around 80k") == 80000 and rupees("worth 15000") == 15000


def test_scripted_calls_pass_and_holdout_is_reported():
    rep = run("mock", "scripted")
    assert rep["passed"] == rep["total"], [x["failures"] for x in rep["scenarios"] if not x["passed"]]
    held = run("mock", "holdout")
    assert held["total"] == 10 and held["passed"] >= 6      # 6/10 for the agent as published; guards regressions only
