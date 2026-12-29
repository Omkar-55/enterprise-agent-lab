import os

os.environ["CLASSIFIER"] = "naive_bayes"

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from app.classifier import NaiveBayesClassifier  # noqa: E402
from app.router import Router, load_taxonomy  # noqa: E402
from evals.run_evals import classification, dialogs  # noqa: E402


def test_call_over_http():
    c = TestClient(server.app)
    assert c.get("/").status_code == 200
    cid = c.post("/api/calls", json={}).json()["call_id"]
    r = c.post(f"/api/calls/{cid}/say", json={"text": "wires are sparking on your pole"}).json()
    assert r["ended"] and r["queue"] == "field_emergency" and r["decisions"][0]["action"] == "urgent_route"


def test_classifier_quality_floor():
    tx = load_taxonomy()
    rep = classification(NaiveBayesClassifier(tx), tx["confidence_threshold"])
    assert rep["accuracy"] >= 0.9 and rep["routed_wrong"] <= 0.05


def test_all_call_flows_pass():
    tx = load_taxonomy()
    rows = dialogs(Router(tx, NaiveBayesClassifier(tx)))
    assert all(r["passed"] for r in rows), [r for r in rows if not r["passed"]]
