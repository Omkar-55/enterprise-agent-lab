import os

os.environ["AGENT_MODE"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from evals.run_evals import run  # noqa: E402


def test_server_call():
    c = TestClient(server.app)
    assert len(c.get("/api/config").json()["roles"]) == 2
    cid = c.post("/api/calls", json={"candidate_id": "C-304"}).json()["call_id"]
    for line in ["yes", "ok"]:
        c.post(f"/api/calls/{cid}/say", json={"text": line})
    r = c.post(f"/api/calls/{cid}/say", json={"text": "I am 17"}).json()
    assert r["ended"] and r["summary"]["status"] == "not_eligible" and r["live"]["scorecard"]["recommendation"] == "not_eligible"


def test_all_eval_scenarios_pass_offline():
    rep = run("mock")
    assert rep["passed"] == rep["total"] and rep["same_questions_same_order"], [s["failures"] for s in rep["scenarios"] if not s["passed"]]
