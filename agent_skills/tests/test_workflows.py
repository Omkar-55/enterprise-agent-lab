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
    ("workflow_sales_quarter_close", WF / "sales-quarter-close" / "run_quarter_close.py",
     ["--as-of", "2026-12-29", "--quarter-start", "2026-10-01", "--quarter-end", "2026-12-31"]),
    ("workflow_outage_follow_up", WF / "outage-follow-up" / "run_outage_follow_up.py", ["--as-of", "2026-12-29"]),
    ("workflow_agent_rollout_review", WF / "agent-rollout-review" / "run_rollout_review.py", []),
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


QC_ARGS = ["--as-of", "2026-12-29", "--quarter-start", "2026-10-01", "--quarter-end", "2026-12-31"]


@pytest.fixture(scope="module")
def quarter():
    return _run(WF / "sales-quarter-close" / "run_quarter_close.py", *QC_ARGS)


def test_quarter_close_accrual_range(quarter):
    a = quarter["accrual"]
    assert a["low_booked_only"] < a["expected_with_commit"] < a["high_with_best_case"]
    assert (a["low_booked_only"], a["expected_with_commit"], a["to_question_flagged_commit"]) == (552000, 1054000, 228000)


def test_quarter_close_flags_only_high_severity_commit(quarter):
    flagged = {d["deal_id"] for r in quarter["reps"] for d in r["flagged_commit_deals"]}
    assert flagged == {"D-303", "D-306"}


def test_quarter_close_accelerators_make_payout_nonlinear(quarter):
    leela = next(r for r in quarter["reps"] if r["rep"] == "Leela")
    extra_bookings = leela["best_case"]
    extra_payout = leela["payout_if_best_case_closes"] - leela["payout_if_commit_closes"]
    assert extra_payout > 0.08 * extra_bookings  # above the base rate because of the 1.5x and 2x tiers


@pytest.fixture(scope="module")
def outage():
    return _run(WF / "outage-follow-up" / "run_outage_follow_up.py", "--as-of", "2026-12-29")


def test_outage_counts_earlier_downtime_this_month(outage):
    i = outage["incident"]
    assert (i["impact_min"], i["month_downtime_min"]) == (44.0, 58.0)


def test_outage_credits_and_actions(outage):
    acts = {a["account_id"]: (a["action"], a["credit"]) for a in outage["accounts"]}
    assert acts == {"A-301": ("credit_and_call", 60000.0), "A-303": ("credit_and_call", 30000.0),
                    "A-302": ("credit", 40000.0), "A-305": ("note", 0.0), "A-304": ("not_affected", 0.0)}
    assert outage["credits_owed"] == 130000.0


def test_outage_missed_ticket_sla_is_shown(outage):
    kestrel = next(a for a in outage["accounts"] if a["account_id"] == "A-301")
    assert kestrel["ticket_sla_missed"] is True


def test_agent_rollout_review_joins_the_three_skills():
    r = _run(WF / "agent-rollout-review" / "run_rollout_review.py")
    lv = {a["action"]: (a["planned_level"], a["level"]) for a in r["actions"]}
    assert r["verdict"] == "hold" and r["pilot"]["affected"] == 4 and r["pilot"]["high"] == 3
    assert lv["update_delivery_address"] == ("auto_log", "approve") and lv["look_up_order"] == ("auto_log", "approve")
    assert lv["issue_refund"] == ("approve", "approve") and lv["book_return_pickup"] == ("auto_log", "auto_log")
    assert r["build_quality"]["measured_in_pilot_pct"] == 80.0
    assert r["build_buy_wait"]["option_on_estimated_quality"] == "build" and r["build_buy_wait"]["option"] == "buy"
