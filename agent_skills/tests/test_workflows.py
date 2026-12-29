"""Workflows chain skills through their scripts. These tests pin the decisions,
so a change to a skill's output that breaks a workflow fails here."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WF = ROOT / "workflows"
GOLDEN = ROOT / "tests" / "golden"


def _run(script, *args):
    p = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


@pytest.fixture(scope="module")
def payment():
    return _run(WF / "weekly-payment-run" / "run_payment_run.py", "--run-date", "2027-01-08")


@pytest.fixture(scope="module")
def accounts():
    return _run(WF / "account-review" / "run_account_review.py", "--as-of", "2026-12-29")


def test_payment_run_actions(payment):
    act = {r["invoice_id"]: r["action"] for r in payment["invoices"]}
    assert act == {"DF-0915": "pay", "AIS/26/2210": "pay", "SL-1001": "pay_after_check",
                   "AIS-26-02210": "hold_match", "KP-6013": "hold_match", "PE-311": "hold_vendor",
                   "BT-4471": "block", "NX-77": "block", "AIS/26/2290": "schedule"}


def test_payment_run_msme_deadline_alert(payment):
    a = payment["msme_alerts"]
    assert [x["invoice_id"] for x in a] == ["KP-6013"]
    assert a[0]["legal_due"] == "2027-01-13" and a[0]["partial_release_possible"] == 110208.0


def test_payment_run_msme_terms_capped_at_45_days(payment):
    pe = next(r for r in payment["invoices"] if r["invoice_id"] == "PE-311")
    assert pe["due_date"] == "2027-02-13"  # receipt 29 Dec, invoice 30 Dec, 60-day terms capped at 45


def test_payment_run_horizon_moves_schedule_to_pay():
    res = _run(WF / "weekly-payment-run" / "run_payment_run.py", "--run-date", "2027-01-08", "--horizon-days", "21")
    assert next(r for r in res["invoices"] if r["invoice_id"] == "AIS/26/2290")["action"] == "pay"


def test_account_review_plans(accounts):
    plan = {p["name"]: p["plan"] for p in accounts["plans"]}
    assert plan == {"Larkspur Logistics": "joint_save", "Granite Health": "joint_save",
                    "Orchid Learning": "collect_first", "Copperline Retail": "collect",
                    "Tidewater Insurance": "expand", "Fernhill Foods": "monitor"}
    assert accounts["arr_in_joint_save"] == 8000000 and accounts["overdue_on_at_risk_accounts"] == 2420000


def test_account_review_billing_comes_from_receivables(accounts):
    # accounts.csv has no overdue column; the score must still see Granite's 75 days.
    g = next(p for p in accounts["plans"] if p["name"] == "Granite Health")
    assert g["oldest_days_overdue"] == 75 and g["tier"] == "amber"


@pytest.mark.parametrize("name,script,args", [
    ("workflow_payment_run", WF / "weekly-payment-run" / "run_payment_run.py", ["--run-date", "2027-01-08"]),
    ("workflow_account_review", WF / "account-review" / "run_account_review.py", ["--as-of", "2026-12-29"]),
    ("workflow_launch_readiness", WF / "ai-launch-readiness" / "run_launch_readiness.py", []),
    ("workflow_audit_readiness", WF / "audit-readiness" / "run_audit_readiness.py",
     ["--start", "2026-07-01", "--end", "2026-12-31", "--as-of", "2027-01-15", "--fieldwork", "2027-02-01"]),
])
def test_workflow_goldens(name, script, args):
    got = _run(script, *args)
    path = GOLDEN / f"{name}.json"
    assert path.exists(), f"no golden {path.name}: write the workflow's JSON output there after checking it"
    assert json.loads(path.read_text()) == got


@pytest.fixture(scope="module")
def launch():
    return _run(WF / "ai-launch-readiness" / "run_launch_readiness.py")


def test_launch_readiness_verdict_and_gates(launch):
    st = {g["gate"]: g["status"] for g in launch["gates"]}
    assert launch["verdict"] == "no_go" and launch["blockers"] == ["answer_quality", "retrieval"]
    assert launch["conditions"] == ["prd"] and st["cost"] == "pass" and st["latency_reliability"] == "pass"


def test_launch_readiness_names_the_weak_question_type(launch):
    r = next(g for g in launch["gates"] if g["gate"] == "retrieval")
    assert "numeric 0%" in r["evidence"] and "numeric" in r["fix"]


def test_launch_readiness_goes_when_criteria_are_loosened(tmp_path):
    import shutil
    d = tmp_path / "data"
    shutil.copytree(WF / "ai-launch-readiness" / "data", d)
    crit = json.loads((d / "launch_criteria.json").read_text())
    crit["gates"]["answer_quality"].update(min_pass_rate=0.8, critical_failures_allowed=2)
    crit["gates"]["retrieval"].update(min_hit_rate=0.7, min_hit_rate_per_query_type=0.0)
    crit["gates"]["prd"]["blocking"] = False
    (d / "launch_criteria.json").write_text(json.dumps(crit))
    res = _run(WF / "ai-launch-readiness" / "run_launch_readiness.py", "--data", str(d))
    assert res["verdict"] == "go_with_conditions" and res["blockers"] == []


AUDIT_ARGS = ["--start", "2026-07-01", "--end", "2026-12-31", "--as-of", "2027-01-15", "--fieldwork", "2027-02-01"]


@pytest.fixture(scope="module")
def audit():
    return _run(WF / "audit-readiness" / "run_audit_readiness.py", *AUDIT_ARGS)


def test_audit_population_gap_found(audit):
    pop = [i for i in audit["fix_list"] if i["control"] == "population"]
    assert len(pop) == 1 and "Neha Joshi" in pop[0]["issue"] and audit["leavers_in_window"] == 4


def test_audit_merges_same_leaver_from_both_sources(audit):
    li = [i for i in audit["fix_list"] if "li.wei" in i["issue"] and "aws" in i["issue"]]
    assert len(li) == 1 and "removal log also" in li[0]["issue"]


def test_audit_fix_by_dates_before_fieldwork_and_ordered(audit):
    assert all(i["fix_by"] < audit["fieldwork"] for i in audit["fix_list"])
    sev = [i["severity"] for i in audit["fix_list"]]
    assert sev == sorted(sev, key=["high", "medium", "low"].index)
