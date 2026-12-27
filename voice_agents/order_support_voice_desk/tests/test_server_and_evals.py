import os

os.environ["AGENT_MODE"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from evals.run_evals import run  # noqa: E402


def test_full_call_over_http():
    c = TestClient(server.app)
    assert c.get("/").status_code == 200
    cfg = c.get("/api/config").json()
    assert cfg["default_mode"] == "mock" and len(cfg["samples"]) == 5
    call = c.post("/api/calls", json={}).json()
    cid = call["call_id"]
    r = c.post(f"/api/calls/{cid}/turn", json={"text": "return the kettle from OD48213, phone ends 2345"}).json()
    assert "1,899 rupees" in r["reply"] and r["verified"]
    r = c.post(f"/api/calls/{cid}/turn", json={"text": "yes"}).json()
    assert any(tc["name"] == "create_return_request" for tc in r["tool_calls"])
    summary = c.post(f"/api/calls/{cid}/end").json()
    assert summary["disposition"] == "resolved_by_agent"
    assert summary["returns"][0]["status"] == "approved"


def test_unknown_call_404():
    c = TestClient(server.app)
    assert c.post("/api/calls/nope/turn", json={"text": "hi"}).status_code == 404


def test_offline_eval_suite_passes():
    report = run("mock")
    failed = [r for r in report["scenarios"] if not r["passed"]]
    assert not failed, failed
