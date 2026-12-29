import os

os.environ["AGENT_MODE"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from app.brains import birth_year, pick_time  # noqa: E402
from evals.run_evals import run  # noqa: E402


def test_server_call():
    c = TestClient(server.app)
    assert len(c.get("/api/config").json()["patients"]) == 5
    cid = c.post("/api/calls", json={}).json()["call_id"]
    r = c.post(f"/api/calls/{cid}/say", json={"text": "my father has chest pain and is sweating"}).json()
    assert "112" in r["reply"] and r["ended"] and r["record"]["emergencies"]


def test_spoken_years_and_times():
    assert birth_year("nineteen eighty four", 2026) == 1984 and birth_year("twenty nineteen", 2026) == 2019
    assert birth_year("born in 2021", 2026) == 2021 and birth_year("two thousand five", 2026) == 2005
    assert pick_time("the 4 pm one") == "16:00" and pick_time("at 12") == "12:00" and pick_time("10:15 is fine") == "10:15"
    assert pick_time("tomorrow") is None


def test_scripted_calls_pass_and_holdout_is_reported():
    rep = run("mock", "scripted")
    assert rep["passed"] == rep["total"], [x["failures"] for x in rep["scenarios"] if not x["passed"]]
    held = run("mock", "holdout")
    assert held["total"] == 10 and held["passed"] >= 5      # first run was 5/10; guards regressions only
