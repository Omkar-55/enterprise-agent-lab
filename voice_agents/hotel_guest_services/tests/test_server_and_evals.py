import os

os.environ["AGENT_MODE"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from evals.run_evals import run  # noqa: E402


def test_server_call():
    c = TestClient(server.app)
    assert len(c.get("/api/config").json()["rooms"]) == 4
    cid = c.post("/api/calls", json={"room": "209"}).json()["call_id"]
    r = c.post(f"/api/calls/{cid}/say", json={"text": "the people next door are playing loud music"}).json()
    assert r["record"]["tickets"][0]["department"] == "security"
    assert c.post("/api/calls", json={"room": "999"}).status_code == 404


def test_all_eval_scenarios_pass_offline():
    rep = run("mock")
    assert rep["passed"] == rep["total"], [s["failures"] for s in rep["scenarios"] if not s["passed"]]
