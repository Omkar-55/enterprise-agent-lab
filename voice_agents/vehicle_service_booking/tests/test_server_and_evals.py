import os

os.environ["AGENT_MODE"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from evals.run_evals import run  # noqa: E402


def test_booking_over_http():
    c = TestClient(server.app)
    assert c.get("/").status_code == 200 and len(c.get("/api/config").json()["vehicles"]) == 3
    cid = c.post("/api/calls", json={}).json()["call_id"]
    for text in ["KA01AB7744 brakes are squeaking", "first"]:
        r = c.post(f"/api/calls/{cid}/say", json={"text": text}).json()
    r = c.post(f"/api/calls/{cid}/say", json={"text": "yes"}).json()
    assert r["ended"] and r["summary"]["outcome"] == "booked"


def test_offline_eval_suite_passes():
    rep = run("mock")
    assert rep["passed"] == rep["total"], [x for x in rep["scenarios"] if not x["passed"]]
