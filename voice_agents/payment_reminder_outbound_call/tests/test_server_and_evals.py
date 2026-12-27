import os

os.environ["AGENT_MODE"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from evals.run_evals import run  # noqa: E402


def test_call_over_http():
    c = TestClient(server.app)
    assert c.get("/").status_code == 200
    plan = c.get("/api/plan").json()["rows"]
    assert {r["account_id"] for r in plan if r["eligible"]} == {"ACC-201", "ACC-202", "ACC-205"}
    call = c.post("/api/calls", json={"account_id": "ACC-201"}).json()
    assert "automated assistant" in call["opening"] and "18,600" not in call["opening"]
    cid = call["call_id"]
    c.post(f"/api/calls/{cid}/say", json={"text": "yes"})
    r = c.post(f"/api/calls/{cid}/say", json={"text": "1991"}).json()
    assert r["verified"] and "18,600" in r["reply"]
    r = c.post(f"/api/calls/{cid}/say", json={"text": "I'll pay the minimum on Friday"}).json()
    assert r["ended"] and r["outcome"] == "promise_to_pay"
    rec = c.post(f"/api/calls/{cid}/end").json()
    assert rec["promises"][0]["amount_inr"] == 1860


def test_gate_blocks_dialing_server_side():
    c = TestClient(server.app)
    r = c.post("/api/calls", json={"account_id": "ACC-201", "now": "2026-12-29T20:00:00+05:30"})
    assert r.status_code == 403 and "calling hours" in r.json()["detail"]
    assert c.post("/api/calls", json={"account_id": "ACC-204"}).status_code == 403


def test_offline_eval_suite_passes():
    rep = run("mock")
    assert rep["passed"] == rep["total"], [r for r in rep["scenarios"] if not r["passed"]]
