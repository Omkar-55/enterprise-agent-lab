import os

os.environ["AGENT_MODE"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from evals.run_evals import run  # noqa: E402


def test_order_over_http():
    c = TestClient(server.app)
    assert c.get("/").status_code == 200
    cid = c.post("/api/calls", json={"retailer_id": "R-101"}).json()["call_id"]
    r = c.post(f"/api/calls/{cid}/say", json={"text": "do peti chai patti aur paanch peti namak"}).json()
    assert len(r["cart"]["lines"]) == 2 and r["order"] is None
    r = c.post(f"/api/calls/{cid}/say", json={"text": "haan"}).json()
    assert r["ended"] and r["order"]["total"] == 2 * 5640 + 5 * 840


def test_offline_eval_suite_passes():
    rep = run("mock")
    assert rep["passed"] == rep["total"], [x for x in rep["scenarios"] if not x["passed"]]
