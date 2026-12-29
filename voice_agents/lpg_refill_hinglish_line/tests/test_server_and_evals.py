import os

os.environ["AGENT_MODE"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from evals.run_evals import run  # noqa: E402
from evals.run_nlu import score  # noqa: E402


def test_server_call_in_devanagari():
    c = TestClient(server.app)
    assert len(c.get("/api/config").json()["consumers"]) == 5
    cid = c.post("/api/calls", json={"caller_id": "9876501205"}).json()["call_id"]
    r = c.post(f"/api/calls/{cid}/say", json={"text": "मेरा सिलेंडर कब आएगा?"}).json()
    assert r["heard_as"] == "mera cylinder kab aayega?" and "nikal chuka" in r["reply"]


def test_all_call_scenarios_pass_offline():
    rep = run("mock")
    assert rep["passed"] == rep["total"], [s["failures"] for s in rep["scenarios"] if not s["passed"]]


def test_normaliser_dev_set_passes_and_holdout_floor():
    dev, held = score("dev"), score("holdout")
    assert dev["passed"] == dev["total"], dev["misses"]
    assert held["passed"] / held["total"] >= 0.8      # first run was 21/25; this only guards against regressions
