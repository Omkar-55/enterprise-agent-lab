import os

os.environ["AGENT_MODE"] = "mock"
from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from evals.run_evals import run  # noqa: E402


def test_server_round_trip():
    c = TestClient(server.app)
    r = c.post("/api/interviews", json={"participant_id": "P1"}).json()
    iid = r["interview_id"]
    assert "Anita" in r["greeting"]
    assert "recorded" in c.post(f"/api/interviews/{iid}/say", json={"text": "yes"}).json()["reply"]
    r = c.post(f"/api/interviews/{iid}/say", json={"text": "yes"}).json()
    assert "your shop" in r["reply"] and r["findings"]["status"] is None


def test_scripted_interviews_pass_offline():
    rep = run("mock", "scripted")
    assert rep["passed"] == rep["total"], [x for x in rep["scenarios"] if not x["passed"]]
