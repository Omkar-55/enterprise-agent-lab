import os

os.environ["AGENT_MODE"] = "mock"
from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from evals.run_evals import run  # noqa: E402


def test_server_round_trip():
    c = TestClient(server.app)
    cid = c.post("/api/calls", json={}).json()["call_id"]
    r = c.post(f"/api/calls/{cid}/say", json={"speaker": "Asha Rao", "text": "this is a sev 1"}).json()
    assert r["reply"] == "" and r["record"]["incident"]["severity"] == 1
    r = c.post(f"/api/calls/{cid}/say", json={"speaker": "Asha Rao", "text": "scribe, wrap up"}).json()
    assert "Sev 1" in r["reply"]


def test_scripted_calls_pass_offline():
    rep = run("mock", "scripted")
    assert rep["passed"] == rep["total"], [r for r in rep["scenarios"] if not r["passed"]]
