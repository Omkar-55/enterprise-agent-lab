import os

os.environ["AGENT_MODE"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from evals.run_evals import run  # noqa: E402


def test_shift_over_http():
    c = TestClient(server.app)
    assert c.get("/").status_code == 200
    cfg = c.get("/api/config").json()
    assert cfg["default_mode"] == "mock" and "W17" in cfg["workers"]
    sid = c.post("/api/shifts", json={"worker_id": "W17"}).json()["session_id"]
    r = c.post(f"/api/shifts/{sid}/say", json={"text": "next pick"}).json()
    assert "rack 12" in r["reply"]
    r = c.post(f"/api/shifts/{sid}/say", json={"text": "picked six check four seven"}).json()
    assert r["tool_calls"][0]["name"] == "confirm_pick" and not r["tool_calls"][0]["is_error"]
    r = c.post(f"/api/shifts/{sid}/say", json={"text": "I cut my hand at dock 1"}).json()
    assert r["alerts"] == 1
    log = c.post(f"/api/shifts/{sid}/end").json()
    assert log["picks_confirmed"][0]["task_id"] == "PK-501" and log["incidents"][0]["type"] == "injury"


def test_unknown_worker_rejected():
    assert TestClient(server.app).post("/api/shifts", json={"worker_id": "X9"}).status_code == 400


def test_offline_eval_suite_passes():
    rep = run("mock")
    assert rep["passed"] == rep["total"], [r for r in rep["scenarios"] if not r["passed"]]
