import csv
import os
from pathlib import Path

os.environ["AGENT_MODE"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from analyze import analyse, coder_eval  # noqa: E402
from app.coder import KeywordCoder  # noqa: E402
from evals.run_evals import run  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def test_server_call_and_dialer_block():
    c = TestClient(server.app)
    assert c.post("/api/calls", json={"job_id": "J-5104"}).status_code == 409
    cid = c.post("/api/calls", json={"job_id": "J-5101"}).json()["call_id"]
    r = c.post(f"/api/calls/{cid}/say", json={"text": "no, wrong number"}).json()
    assert r["ended"] and r["summary"]["status"] == "wrong_person"
    assert "Post-visit survey" in c.get("/report").text


def test_all_eval_scenarios_pass_offline():
    rep = run("mock")
    assert rep["passed"] == rep["total"], [s["failures"] for s in rep["scenarios"] if not s["passed"]]


def test_report_finds_the_planted_patterns():
    rep = analyse(list(csv.DictReader((ROOT / "samples" / "responses.csv").open())), KeywordCoder())
    techs = {t["technician"]: t for t in rep["technicians"]}
    assert techs["Imran"].get("below_others") and not techs["Sunil"]["enough_data"]
    assert {"technician_punctuality", "technician_conduct", "not_fixed"} & {d["code"] for d in rep["drivers"][:3]}
    assert all(q["priority"] == "urgent" for q in rep["callback_queue"] if "safety_concern" in q.get("verbatim", "") or q["team"] == "safety")


def test_coder_eval_reports_both_sets():
    res = coder_eval(KeywordCoder())
    assert res["verbatims"]["f1"] > res["verbatims_holdout"]["f1"]   # tuned on the dev set; held-out is the honest number
