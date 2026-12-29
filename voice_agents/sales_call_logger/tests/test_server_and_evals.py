import os

os.environ["AGENT_MODE"] = "mock"
from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from evals.run_evals import run  # noqa: E402


def test_server_round_trip():
    c = TestClient(server.app)
    r = c.post("/api/debriefs").json()
    did = r["debrief_id"]
    r = c.post(f"/api/debriefs/{did}/say", json={"text": "Northwind want a proposal for 12 lakh"}).json()
    assert "Shall I save" in r["reply"] and r["pending"]["amount_inr"] == 1200000
    r = c.post(f"/api/debriefs/{did}/say", json={"text": "yes"}).json()
    assert r["saved"]["stage"] == "proposal" and r["opportunity"]["amount_inr"] == 1200000


def test_scripted_debriefs_pass_offline():
    rep = run("mock", "scripted")
    assert rep["passed"] == rep["total"], [x for x in rep["scenarios"] if not x["passed"]]
