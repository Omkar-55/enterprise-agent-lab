from fastapi.testclient import TestClient

import server
from evals.run_evals import run


def test_session_flow():
    c = TestClient(server.app)
    assert len(c.get("/api/calls").json()["calls"]) >= 15
    sid = c.post("/api/sessions", json={"detector": "keyword"}).json()["session_id"]
    r = c.post(f"/api/sessions/{sid}/utterance", json={"speaker": "customer", "text": "I'm moving house, card 4111 1111 1111 1111", "t": 2}).json()
    assert {e["type"] for e in r["events"]} >= {"intent", "pii"} and "4111 1111" not in r["stored_text"]
    end = c.post(f"/api/sessions/{sid}/end").json()
    assert end["wrap_up"]["wrap_code"] == "MOVE-HOME" and end["summary_source"] == "template"
    assert c.post("/api/sessions/nope/utterance", json={"speaker": "agent", "text": "hi"}).status_code == 404


def test_recorded_calls_pass_clean_and_noisy():
    rep = run("mock")
    assert rep["passed"] == rep["total"] and rep["false_alarms"] == 0, [c for c in rep["calls"] if not c["passed"]]


def test_holdout_is_reported_not_hidden():
    hold = run("mock", "calls/holdout_v2")
    assert hold["total"] == 8 and hold["false_alarms"] == 0 and 0 <= hold["prompt_recall"] < 1   # reported as is, not tuned
    dev = run("mock", "calls_dev")
    assert dev["passed"] == dev["total"]


def test_hard_calls_pass_clean_and_noisy():
    rep = run("mock", "calls_hard")
    assert rep["passed"] == rep["total"], [c for c in rep["calls"] if not c["passed"]]
