import os

os.environ["AGENT_MODE"] = "mock"
from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from evals.run_evals import run  # noqa: E402


def test_server_round_trip():
    c = TestClient(server.app)
    r = c.post("/api/calls").json()
    cid = r["call_id"]
    assert "account number" in r["greeting"]
    c.post(f"/api/calls/{cid}/caller", json={"text": "KF20431 560034"})
    r = c.post(f"/api/calls/{cid}/caller", json={"text": "the internet is down"}).json()
    r = c.post(f"/api/calls/{cid}/caller", json={"text": "yes I restarted it"}).json()
    assert "Priya Nair" in r["brief"]
    r = c.post(f"/api/calls/{cid}/colleague", json={"text": "put them through"}).json()
    assert r["outcome"] == "connected" and "Meera" in r["to_caller"]


def test_scripted_calls_pass_offline():
    rep = run("mock", "scripted")
    assert rep["passed"] == rep["total"], [x for x in rep["scenarios"] if not x["passed"]]
