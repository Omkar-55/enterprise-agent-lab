import os

os.environ["AGENT_MODE"] = "mock"
from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from evals.run_evals import run  # noqa: E402


def test_server_round_trip():
    c = TestClient(server.app)
    r = c.post("/api/campaigns", json={}).json()
    cid = r["campaign_id"]
    assert "Kavya" in r["greeting"]
    r = c.post(f"/api/campaigns/{cid}/say", json={"text": "yes, speaking"}).json()
    assert "1,440 rupees" in r["reply"]
    r = c.post(f"/api/campaigns/{cid}/say", json={"text": "no thanks"}).json()
    assert r["call_open"] is False
    r = c.post(f"/api/campaigns/{cid}/next", json={}).json()
    assert "Farhan" in r["greeting"]


def test_scripted_campaigns_pass_offline():
    rep = run("mock", "scripted")
    assert rep["passed"] == rep["total"], [x for x in rep["scenarios"] if not x["passed"]]
