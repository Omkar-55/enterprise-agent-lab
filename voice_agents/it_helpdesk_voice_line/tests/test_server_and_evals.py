import os

os.environ["AGENT_MODE"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from evals.run_evals import run  # noqa: E402


def test_server_call():
    c = TestClient(server.app)
    assert len(c.get("/api/config").json()["employees"]) == 7
    cid = c.post("/api/calls", json={}).json()["call_id"]
    r = c.post(f"/api/calls/{cid}/say", json={"text": "I need access to SAP, E1042"}).json()
    assert r["record"]["access_requests"][0]["status"] == "pending_approval" and r["record"]["verified"]


def test_scripted_calls_pass_and_holdout_is_reported():
    rep = run("mock", "scripted")
    assert rep["passed"] == rep["total"], [x["failures"] for x in rep["scenarios"] if not x["passed"]]
    held = run("mock", "holdout")
    assert held["total"] == 10 and held["passed"] >= 6      # strict checks: 7/10 (motor), 6/10 (helpdesk); guards regressions only
