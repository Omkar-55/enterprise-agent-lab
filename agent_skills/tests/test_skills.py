"""Tests for the agent skills pack. Run from agent_skills/: python3 -m pytest -q"""
import csv
import importlib.util
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"


def load(skill, script):
    path = SKILLS / skill / "scripts" / script
    spec = importlib.util.spec_from_file_location(path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bank = load("bank-statement-underwriting", "analyze_statement.py")
sla = load("support-ticket-triage", "sla_queue.py")
prd = load("prd-launch-brief", "prd_lint.py")
validator_path = ROOT / "harness" / "validate_skills.py"
POLICY = json.loads((SKILLS / "bank-statement-underwriting/assets/policy.json").read_text())
SLA_POLICY = json.loads((SKILLS / "support-ticket-triage/assets/sla_policy.json").read_text())


# ---------- golden examples ----------
CASES = json.loads((ROOT / "harness/examples.json").read_text())


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_examples_match_golden(case):
    r = subprocess.run([sys.executable, *case["args"]], cwd=SKILLS / case["skill"], capture_output=True, text=True)
    assert r.returncode == case["exit"], r.stderr
    golden = json.loads((ROOT / "tests/golden" / f"{case['id']}.json").read_text())
    assert json.loads(r.stdout) == golden


def test_all_skills_valid():
    r = subprocess.run([sys.executable, str(validator_path)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


# ---------- bank statement ----------
def write_csv(tmp_path, header, rows):
    p = tmp_path / "s.csv"
    with open(p, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return p


def test_bank_header_aliases_and_balance_fill(tmp_path):
    p = write_csv(tmp_path, ["Transaction Date", "Particulars", "Dr", "Cr"], [
        ["01-Jan-2026", "NEFT-ACME LTD-SALARY JAN", "", "50,000.00"],
        ["05-Jan-2026", "ACH D-SOME BANK-EMI", "10000", ""],
    ])
    rows = bank.load_statement(p)
    assert [r["balance"] for r in rows] == [50000.0, 40000.0]


def test_bank_missing_column_is_clear_error(tmp_path):
    p = write_csv(tmp_path, ["when", "what", "amount"], [["2026-01-01", "x", "1"]])
    with pytest.raises(bank.StatementError, match="Could not find column"):
        bank.load_statement(p)


def test_bank_salaried_story():
    res = bank.analyze(bank.load_statement(SKILLS / "bank-statement-underwriting/examples/salaried_statement.csv"), POLICY, 25000)
    assert res["monthly_income_estimate"] == 142500
    assert res["foir"] <= POLICY["max_foir"]                  # existing obligations pass
    assert {f["code"] for f in res["flags"]} == {"HIGH_FOIR_WITH_PROPOSED"}
    assert 0 < res["max_eligible_new_emi"] < 25000
    types = {o["counterparty"]: o["type"] for o in res["fixed_obligations"]}
    assert "rent" in types.values() and "emi" in types.values()
    assert not any("SIP" in o["counterparty"] for o in res["fixed_obligations"])


def test_bank_stressed_story():
    res = bank.analyze(bank.load_statement(SKILLS / "bank-statement-underwriting/examples/stressed_msme_statement.csv"), POLICY, 15000)
    codes = {f["code"] for f in res["flags"]}
    assert {"HIGH_FOIR", "BOUNCES", "HIGH_CASH_DEPOSITS", "LARGE_UNEXPLAINED_CREDITS"} <= codes
    assert len(res["bounces"]) == 2 and res["bounce_charges"] == 2
    assert not any("CASH" in i["counterparty"] for i in res["recurring_income"])
    assert res["recommendation"] == "refer_to_credit_officer"


# ---------- SLA clock ----------
TZ = sla._tz("+05:30")
CAL = sla.Calendar(SLA_POLICY, TZ)


def ts(s):
    return datetime.fromisoformat(s)


@pytest.mark.parametrize("start,minutes,expected", [
    ("2026-12-28T10:00:00+05:30", 60, "2026-12-28T11:00:00+05:30"),   # same day
    ("2026-12-28T17:30:00+05:30", 60, "2026-12-29T09:30:00+05:30"),   # rolls overnight
    ("2026-12-26T12:00:00+05:30", 30, "2026-12-28T09:30:00+05:30"),   # Saturday -> Monday
    ("2026-12-24T17:00:00+05:30", 120, "2026-12-28T10:00:00+05:30"),  # skips Christmas + weekend
    ("2026-12-31T08:00:00+05:30", 600, "2027-01-04T10:00:00+05:30"),  # skips New Year holiday
])
def test_add_business_minutes(start, minutes, expected):
    assert CAL.add_business_minutes(ts(start), minutes) == ts(expected)


def test_business_minutes_between_roundtrip():
    a = ts("2026-12-24T15:30:00+05:30")
    b = CAL.add_business_minutes(a, 240)
    assert CAL.business_minutes_between(a, b) == 240


def test_sla_rejects_unknown_labels():
    rows = [{"ticket_id": "X", "created_at": "2026-12-28T10:00:00+05:30", "customer_tier": "gold",
             "category": "payments_failure", "priority": "P0"}]
    errs = sla.validate(rows, SLA_POLICY)
    assert any("customer_tier" in e for e in errs) and any("priority" in e for e in errs)


def test_sla_enterprise_runs_24x7():
    rows = [{"ticket_id": "E", "created_at": "2026-12-27T02:00:00+05:30", "customer_tier": "enterprise",
             "category": "payments_failure", "priority": "P1"}]
    q = sla.build_queue(rows, SLA_POLICY, ts("2026-12-27T02:25:00+05:30"))  # 5 of 30 min left
    assert q[0]["first_response_due"] == "2026-12-27T02:30:00+05:30"
    assert q[0]["status"] == "at_risk" and q[0]["page_oncall"]


# ---------- PRD lint ----------
def test_prd_placeholders_flagged():
    res = prd.lint("# X\n\n## Problem\nSomething TBD here with enough words to count as a body.\n")
    assert any("TBD" in i["message"] for i in res["issues"])


def test_prd_kill_switch_required():
    md = (SKILLS / "prd-launch-brief/examples/good_prd.md").read_text().replace("Kill switch", "Note").replace("falls back", "goes")
    md = md.replace("feature flag", "setting").replace("turning it off", "changing it")
    res = prd.lint(md)
    assert any("kill switch" in i["message"].lower() for i in res["issues"])


def test_prd_template_is_not_ready():
    res = prd.lint((SKILLS / "prd-launch-brief/assets/prd_template.md").read_text())
    assert res["grade"] == "not ready"


# ---------- validator catches bad skills ----------
def test_validator_rejects_bad_name(tmp_path):
    bad = tmp_path / "Bad_Skill"
    bad.mkdir()
    (bad / "SKILL.md").write_text("---\nname: Bad_Skill\ndescription: x\n---\nSee scripts/missing.py\n")
    r = subprocess.run([sys.executable, str(validator_path), str(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 1
    assert "invalid name" in r.stdout and "missing.py" in r.stdout


# ---------- skill eval harness (offline) ----------
spec = importlib.util.spec_from_file_location("skill_eval", ROOT / "harness/skill_eval.py")
skill_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(skill_eval)


def test_sandbox_blocks_escape(tmp_path):
    sb = skill_eval.Sandbox(tmp_path)
    assert "escapes" in sb.dispatch("read_skill_file", {"skill": "prd-launch-brief", "path": "../../harness/skill_eval.py"})
    assert "escapes" in sb.dispatch("write_file", {"path": "../evil.txt", "content": "x"})
    assert "error" in sb.dispatch("run_skill_script", {"skill": "prd-launch-brief", "script": "../../../harness/run_examples.py"})
    assert "bad tool call" in sb.dispatch("dispatch", {})


def test_graders():
    case = {"skill": "support-ticket-triage", "graders": [
        {"type": "number_near", "label": "n", "target": 142500, "tol": 0.01},
        {"type": "number_near", "label": "p", "target": 49.9, "tol": 0.02, "percent": True},
        {"type": "near", "label": "r", "a": "T-1007", "b": "at risk", "window": 50},
        {"type": "labels", "label": "l", "expected_file": "examples/tickets_labelled.csv", "field": "priority", "min": 0.1}]}
    ans = "Income INR 1,42,500. FOIR 49.9 %. T-1007 is at risk.\n```csv\nticket_id,priority\nT-1001,P1\n```"
    assert [g["pass"] for g in skill_eval.grade(case, ans)] == [True, True, True, True]


def test_mock_eval_end_to_end(tmp_path):
    r = subprocess.run([sys.executable, str(ROOT / "harness/skill_eval.py"), "--provider", "mock", "--out", str(tmp_path)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    data = json.loads(next(tmp_path.glob("*.json")).read_text())
    skill_runs = [x for x in data["runs"] if x["mode"] == "skill"]
    assert all(all(g["pass"] for g in x["grades"]) for x in skill_runs)


# ---------- supply chain exceptions ----------
sc = load("supply-chain-exceptions", "exceptions.py")
SC_TH = json.loads((SKILLS / "supply-chain-exceptions/assets/thresholds.json").read_text())


def _sc(pos, inv, ships=(), as_of="2026-12-28"):
    from datetime import date
    return sc.analyze(pos, inv, list(ships), date.fromisoformat(as_of), SC_TH)


def test_sc_stockout_before_supply_is_critical():
    inv = [{"sku": "A", "on_hand": "100", "avg_daily_demand": "20", "lead_time_days": "10"}]
    pos = [{"po_id": "P1", "supplier": "S", "sku": "A", "qty_ordered": "500", "promised_date": "2027-01-10"}]
    ex = _sc(pos, inv)["exceptions"]
    so = [e for e in ex if e["type"] == "STOCKOUT_RISK"]
    assert so and so[0]["severity"] == "critical" and so[0]["projected_stockout"] == "2027-01-02"


def test_sc_supply_in_time_no_stockout():
    inv = [{"sku": "A", "on_hand": "100", "avg_daily_demand": "20", "lead_time_days": "10"}]
    pos = [{"po_id": "P1", "supplier": "S", "sku": "A", "qty_ordered": "500", "promised_date": "2026-12-30"}]
    assert not [e for e in _sc(pos, inv)["exceptions"] if e["type"] == "STOCKOUT_RISK"]


def test_sc_late_po_with_revised_date_after_stockout():
    inv = [{"sku": "A", "on_hand": "100", "avg_daily_demand": "20", "lead_time_days": "3"}]
    pos = [{"po_id": "P1", "supplier": "S", "sku": "A", "qty_ordered": "500",
            "promised_date": "2026-12-25", "revised_date": "2027-01-05"}]
    late = [e for e in _sc(pos, inv)["exceptions"] if e["type"] == "PO_LATE"][0]
    assert late["severity"] == "critical" and late["days_late"] == 3


def test_sc_shipment_delay_moves_supply():
    inv = [{"sku": "A", "on_hand": "200", "avg_daily_demand": "20", "lead_time_days": "15"}]
    pos = [{"po_id": "P1", "supplier": "S", "sku": "A", "qty_ordered": "500", "promised_date": "2027-01-05"}]
    ships = [{"shipment_id": "SH", "po_id": "P1", "sku": "A", "carrier": "C", "planned_eta": "2027-01-05", "current_eta": "2027-01-12"}]
    types = {e["type"]: e["severity"] for e in _sc(pos, inv, ships)["exceptions"]}
    assert types["SHIPMENT_DELAYED"] == "critical" and types["STOCKOUT_RISK"] == "critical"


def test_sc_missing_column_error(tmp_path):
    p = tmp_path / "pos.csv"
    p.write_text("po,sku\n1,A\n")
    with pytest.raises(sc.InputError, match="missing columns"):
        sc.read_csv(p, ["po_id", "supplier"])


# ---------- eval case writer ----------
sys.path.insert(0, str(SKILLS / "eval-case-writer/scripts"))
ev_check = load("eval-case-writer", "check_eval_set.py")
ev_score = load("eval-case-writer", "score_outputs.py")
EV = SKILLS / "eval-case-writer/examples"


def test_eval_requirements_parsed():
    assert ev_check.read_requirements(EV / "refund_assistant_spec.md") == ["R1", "R2", "R3", "R4", "R5", "R6"]


def test_eval_good_set_valid_and_covered():
    from evalset import load_jsonl
    res = ev_check.check(load_jsonl(EV / "refund_cases.jsonl"), ev_check.read_requirements(EV / "refund_assistant_spec.md"))
    assert res["valid"] and not res["warnings"]


def test_eval_weak_set_rejected():
    from evalset import load_jsonl
    res = ev_check.check(load_jsonl(EV / "weak_cases.jsonl"), ev_check.read_requirements(EV / "refund_assistant_spec.md"))
    assert not res["valid"]
    joined = " ".join(res["errors"] + res["warnings"])
    for needle in ("duplicate id", "R9", "no cases", "too vague", "near-duplicate"):
        assert needle in joined


def test_eval_critical_failure_blocks_launch():
    cases = [{"id": "a", "requirement": ["R1"], "category": "happy_path", "severity": "critical", "input": "x",
              "checks": [{"type": "contains", "values": ["ok"]}]}] + [
             {"id": f"b{i}", "requirement": ["R1"], "category": "happy_path", "input": "x",
              "checks": [{"type": "contains", "values": ["ok"]}]} for i in range(20)]
    outputs = [{"id": "a", "output": "no"}] + [{"id": f"b{i}", "output": "ok"} for i in range(20)]
    res = ev_score.score(cases, outputs, pass_bar=0.9)
    assert res["pass_rate"] > 0.9 and not res["meets_bar"] and res["critical_failures"] == ["a"]


def test_eval_rubric_needs_judge_until_judged():
    cases = [{"id": "r", "requirement": ["R1"], "category": "edge_case", "input": "x",
              "checks": [{"type": "rubric", "criteria": ["Reply is polite to the customer."]}]}]
    outs = [{"id": "r", "output": "hi"}]
    assert ev_score.score(cases, outs)["needs_judge"] == ["r"]
    assert ev_score.score(cases, outs, [{"id": "r", "pass": False, "note": "rude"}])["failures"][0]["reasons"] == ["rubric: rude"]


# ---------- financial ratio review ----------
fr = load("financial-ratio-review", "ratios.py")
FR_BANDS = json.loads((SKILLS / "financial-ratio-review/assets/sector_bands.json").read_text())


def test_fr_formulas(tmp_path):
    p = tmp_path / "f.csv"
    p.write_text("item,FY1\nrevenue,1000\ncogs,600\noperating_expenses,200\ndepreciation,50\ninterest_expense,30\n"
                 "cash,100\nreceivables,200\ninventory,150\ncurrent_assets,500\ncurrent_liabilities,250\n"
                 "payables,120\ntotal_debt,400\ntotal_equity,600\ncfo,180\ncapex,80\nprincipal_repayment,70\n")
    years, data = fr.read_financials(p)
    r = fr.compute(years, data)["FY1"]
    assert r["ebitda"] == 200 and r["gross_margin"] == 0.4 and r["interest_coverage"] == 5.0
    assert r["dscr"] == 2.0 and r["dso_days"] == 73.0 and r["free_cash_flow"] == 100
    assert round(r["net_debt_to_ebitda"], 2) == 1.5 and r["quick_ratio"] == 1.4


def test_fr_missing_item_named(tmp_path):
    p = tmp_path / "f.csv"
    p.write_text("item,FY1\nrevenue,1000\n")
    with pytest.raises(fr.InputError, match="missing line items"):
        fr.read_financials(p)


def test_fr_sector_override_and_rating():
    b = fr.bands_for("retail", FR_BANDS)
    assert b["dso_days"]["good"] == 10 and b["debt_to_equity"] == FR_BANDS["default"]["debt_to_equity"]
    assert fr.rate(0.5, {"higher": False, "good": 1, "watch": 2}) == "green"
    assert fr.rate(2.5, {"higher": False, "good": 1, "watch": 2}) == "red"
    with pytest.raises(fr.InputError):
        fr.bands_for("airline", FR_BANDS)


def test_fr_example_story():
    years, data = fr.read_financials(SKILLS / "financial-ratio-review/examples/components_maker_financials.csv")
    ratios = fr.compute(years, data)
    rv = fr.review(years, ratios, fr.bands_for("manufacturing", FR_BANDS))
    assert rv["overall"] == "weak"
    assert {"dso_days", "interest_coverage", "cfo_to_ebitda"} <= set(rv["red"])
    assert any(t["ratio"] == "dso_days" for t in rv["trends"])


# ---------- invoice three-way match ----------
ap = load("invoice-three-way-match", "match.py")
AP_POLICY = json.loads((SKILLS / "invoice-three-way-match/assets/match_policy.json").read_text())
PO = [{"po_id": "P", "po_line": "1", "vendor": "V", "qty": "100", "unit_price": "10", "tax_rate": "0.18"}]
GRN = [{"po_id": "P", "po_line": "1", "qty_received": "60"}]


def inv(id_, qty, price="10", date_="2026-12-01", vendor="V", total=""):
    return {"invoice_id": id_, "vendor": vendor, "invoice_date": date_, "po_id": "P", "po_line": "1",
            "qty": qty, "unit_price": price, "tax_rate": "0.18", "invoice_total": total}


def codes(res, i):
    return [x["code"] for x in res["invoices"][i]["issues"]]


def test_ap_partial_billing_runs_cumulatively():
    res = ap.match(PO, GRN, [inv("A1", "50"), inv("A2", "20", date_="2026-12-05")], AP_POLICY)
    assert res["invoices"][0]["decision"] == "approve"
    assert codes(res, 1) == ["QTY_OVER_RECEIPT"]
    assert res["invoices"][1]["amount_at_risk"] == round(10 * 10 * 1.18, 2)  # 10 units over


def test_ap_price_within_tolerance_passes():
    res = ap.match(PO, GRN, [inv("A1", "10", price="10.09")], AP_POLICY)  # abs tolerance 1.0 dominates
    assert res["invoices"][0]["decision"] == "approve"
    res = ap.match(PO, GRN, [inv("A1", "10", price="12")], AP_POLICY)
    assert codes(res, 0) == ["PRICE_VARIANCE"]


def test_ap_duplicate_number_normalised():
    res = ap.match(PO, GRN, [inv("INV/001", "10"), inv("INV-1", "10", date_="2026-12-09")], AP_POLICY)
    assert "DUPLICATE_NUMBER" in codes(res, 1)


def test_ap_possible_duplicate_by_amount():
    res = ap.match(PO, GRN, [inv("X1", "10"), inv("Y9", "10", date_="2026-12-10")], AP_POLICY)
    assert "POSSIBLE_DUPLICATE" in codes(res, 1)


def test_ap_vendor_mismatch_and_total():
    res = ap.match(PO, GRN, [inv("Z", "10", vendor="Other", total="999")], AP_POLICY)
    assert {"VENDOR_MISMATCH", "TOTAL_MISMATCH"} <= set(codes(res, 0))


# ---------- contract obligations ----------
co = load("contract-obligations", "obligations.py")
CO_EX = json.loads((SKILLS / "contract-obligations/examples/extractions.json").read_text())


def _co(contracts, as_of="2026-12-29", horizon=120, cdir=None):
    from datetime import date
    return co.build(contracts, date.fromisoformat(as_of), horizon, cdir)


def test_co_notice_deadline_upcoming_is_urgent():
    c = {"contract_id": "X", "end_date": "2027-03-20", "auto_renew": True, "renewal_term_months": 12,
         "non_renewal_notice_days": 60, "evidence": {"end_date": "q", "auto_renew": "q", "non_renewal_notice_days": "q"}}
    res = _co([c])
    assert res["calendar"][0]["date"] == "2027-01-19" and res["calendar"][0]["urgent"]


def test_co_missed_deadline_rolls_to_next_term():
    res = _co([CO_EX[0]], horizon=400)
    kinds = [(e["kind"], e["date"]) for e in res["calendar"] if e["contract_id"] == "CT-101"]
    assert ("auto_renewal_locked", "2027-02-01") in kinds
    assert ("renewal_decision", "2027-12-02") in kinds  # next term ends 2028-01-31, minus 60 days


def test_co_recurrences():
    from datetime import date
    assert co.next_dates({"recurrence": "monthly", "day": 31}, date(2027, 2, 1), date(2027, 3, 1)) == [date(2027, 2, 28)]
    assert co.next_dates({"recurrence": "annual", "month": 4, "day": 1}, date(2026, 12, 29), date(2028, 1, 1)) == [date(2027, 4, 1)]
    assert co.next_dates({"event": "on termination"}, date(2026, 1, 1), date(2027, 1, 1)) == []


def test_co_quote_check_catches_unsupported_value():
    bad = json.loads(json.dumps(CO_EX[2]))
    bad["evidence"]["payment_terms_days"] = "within thirty (30) days of receiving a correct invoice"
    res = _co([bad], cdir=SKILLS / "contract-obligations/examples")
    assert res["register"][0]["unsupported_fields"] == ["evidence.payment_terms_days"]


def test_co_whitespace_and_case_ignored_in_quotes():
    ok = json.loads(json.dumps(CO_EX[2]))
    ok["evidence"]["end_date"] = "CONTINUES   until 14 June\n2027"
    res = _co([ok], cdir=SKILLS / "contract-obligations/examples")
    assert res["register"][0]["unsupported_fields"] == []


# ---------- metric definition check ----------
mc = load("metric-definition-check", "check_metric.py")
MC_METRICS = json.loads((SKILLS / "metric-definition-check/assets/metrics.json").read_text())
MC_CON = mc.load_fixture(SKILLS / "metric-definition-check/examples/fixture")


def test_mc_reference_queries_pass_themselves():
    for name, m in MC_METRICS["metrics"].items():
        assert mc.check(name, m["reference_sql"], MC_METRICS, MC_CON)["verdict"] == "pass", name


def test_mc_each_variant_is_caught_and_named():
    for name, m in MC_METRICS["metrics"].items():
        for bug, vsql in m["variants"].items():
            res = mc.check(name, vsql, MC_METRICS, MC_CON)
            assert res["verdict"] == "fail", (name, bug)
            assert bug in res["likely_bug"], (name, bug, res["likely_bug"])


def test_mc_refuses_writes():
    res = mc.check("active_buyers", "DELETE FROM orders", MC_METRICS, MC_CON)
    assert res["verdict"] == "fail" and any(x["level"] == "error" for x in res["lint"]) and not res["periods"]


def test_mc_fixture_has_the_traps():
    late_utc = MC_CON.execute("SELECT COUNT(*) FROM orders WHERE time(created_at) >= '18:30:00'").fetchone()[0]
    test_orders = MC_CON.execute("SELECT COUNT(*) FROM orders o JOIN users u USING(user_id) WHERE u.is_test=1").fetchone()[0]
    assert late_utc > 10 and test_orders > 3


def test_mc_sql_error_reported():
    res = mc.check("active_buyers", "SELECT COUNT(DISTINCT nope) FROM orders", MC_METRICS, MC_CON)
    assert res["verdict"] == "fail" and res["periods"][0]["error"]


# ---------- A/B test readout ----------
ab = load("ab-test-readout", "readout.py")
AB = SKILLS / "ab-test-readout/examples"


def test_ab_stats_functions():
    assert abs(ab.norm_ppf(0.975) - 1.959964) < 1e-5
    assert abs(ab.chi2_sf(3.841459, 1) - 0.05) < 1e-4
    assert abs(ab.chi2_sf(5.991465, 2) - 0.05) < 1e-4


def test_ab_plan_matches_textbook():
    # 5% -> 5.5% at alpha 0.05, power 0.8: about 31,200 per arm
    assert 31000 < ab.plan(0.05, 0.10)["users_per_arm"] < 31500


def test_ab_decisions_on_examples():
    dec = lambda f: {k: v["decision"] for k, v in ab.readout(json.loads((AB / f).read_text()))["decisions"].items()}
    assert dec("ai_product_qa.json") == {"treatment": "ship_with_caution"}
    assert dec("srm_broken.json") == {"treatment": "invalid"}
    assert dec("search_ranking_three_arm.json") == {"model_a": "keep_running", "model_b": "keep_running"}


def test_ab_guardrail_harm_blocks_ship():
    exp = json.loads((AB / "ai_product_qa.json").read_text())
    exp["variants"]["treatment"]["metrics"]["page_load_ms"]["mean"] = 2100  # +14%, limit 5%
    assert ab.readout(exp)["decisions"]["treatment"]["decision"] == "dont_ship"


def test_ab_holm_correction():
    assert ab.holm({"a": 0.01, "b": 0.04}, 0.05) == {"a": True, "b": True}
    assert ab.holm({"a": 0.03, "b": 0.04}, 0.05) == {"a": False, "b": False}


# ---------- vendor onboarding checks ----------
vc = load("vendor-onboarding-checks", "check_vendors.py")
VC_REF = json.loads((SKILLS / "vendor-onboarding-checks/assets/reference_data.json").read_text())


def _gst(state, pan):
    s = state + pan + "1Z"
    return s + vc.gstin_check_digit(s)


def _vendor(**kw):
    base = dict(request_id="R", legal_name="Nilgiri Packaging Pvt Ltd", constitution="company", pan="ZZZCN0022Z",
                gstin=_gst("29", "ZZZCN0022Z"), state="Karnataka", ifsc="HDFC0001234", bank_account="50200012345678",
                bank_account_name="Nilgiri Packaging Pvt Ltd", udyam="", payment_terms_days="30", directors="")
    base.update(kw)
    return base


def _codes(v, master=(), wl=()):
    return {f["code"] for f in vc.check_vendor(v, list(master), list(wl), VC_REF)["findings"]}


def test_vc_gstin_checksum_known_valid():
    # the two skills' check-digit code was written separately; they must agree on a patterned sample GSTIN
    g14 = "29ZZZCN0002Z1Z"
    assert gst.gstin_ok(g14 + vc.gstin_check_digit(g14))
    assert not gst.gstin_ok(g14 + ("A" if vc.gstin_check_digit(g14) != "A" else "B"))


def test_vc_clean_vendor_is_ready():
    assert vc.check_vendor(_vendor(), [], [], VC_REF)["status"] == "ready"


def test_vc_single_typo_in_gstin_caught():
    good = _gst("29", "ZZZCN0022Z")
    typo = good[:14] + ("0" if good[14] != "0" else "1")
    assert "GSTIN_CHECKSUM" in _codes(_vendor(gstin=typo))


def test_vc_pan_rules():
    assert "PAN_ENTITY_MISMATCH" in _codes(_vendor(constitution="firm"))
    assert "PAN_NAME_LETTER" in _codes(_vendor(legal_name="Zenith Packaging Pvt Ltd"))
    assert "PAN_FORMAT" in _codes(_vendor(pan="XQKCN48210"))


def test_vc_duplicate_and_watchlist():
    master = [{"vendor_id": "V1", "legal_name": "Other Co", "pan": "", "gstin": "", "bank_account": "50200012345678"}]
    assert "DUPLICATE_VENDOR" in _codes(_vendor(), master)
    wl = [{"name": "Kavya Iyar", "reason": "test"}]
    assert "WATCHLIST_HIT" in _codes(_vendor(directors="Kavya Iyer"), wl=wl)


# ---------- pipeline review ----------
pr = load("pipeline-review", "pipeline.py")
PR_CFG = json.loads((SKILLS / "pipeline-review/assets/stages.json").read_text())


def _deal(**kw):
    base = dict(deal_id="D", account="A", owner="R", stage="negotiation", amount="100", close_date="2026-12-31",
                stage_entered_date="2026-12-20", last_activity_date="2026-12-28", next_step="call", forecast_category="commit",
                close_date_changes="0")
    base.update(kw)
    return base


def _pr(deals, quotas=({"owner": "R", "quota": "1000"},)):
    from datetime import date
    return pr.review(deals, list(quotas), PR_CFG, date(2026, 12, 29), date(2026, 10, 1), date(2026, 12, 31))


def test_pr_clean_commit_counts_fully():
    res = _pr([_deal()])
    assert res["team"]["forecast_call"] == 100 and res["team"]["risk_adjusted_call"] == 100 and not res["deal_issues"]


def test_pr_early_commit_removed_from_risk_adjusted():
    res = _pr([_deal(stage="proposal")])
    assert res["team"]["risk_adjusted_call"] == 0
    assert res["deal_issues"][0]["flags"][0]["code"] == "EARLY_COMMIT"


def test_pr_out_of_quarter_not_counted():
    res = _pr([_deal(close_date="2027-02-01")])
    assert res["team"]["forecast_call"] == 0


def test_pr_closed_won_and_coverage():
    res = _pr([_deal(stage="closed_won", forecast_category="closed"), _deal(deal_id="E", forecast_category="pipeline", amount="900", stage="discovery")])
    rep = res["reps"][0]
    assert rep["closed_won"] == 100 and rep["gap_to_quota"] == 900 and rep["coverage"] == 1.0


def test_pr_unknown_stage_errors():
    with pytest.raises(pr.InputError):
        _pr([_deal(stage="verbal")])


# ---------- cloud cost review ----------
cc = load("cloud-cost-review", "cost_review.py")
CC_TH = json.loads((SKILLS / "cloud-cost-review/assets/thresholds.json").read_text())


def _series(values, start="2026-12-01", proj="p", svc="s", team="t"):
    from datetime import date, timedelta
    d0 = date.fromisoformat(start)
    return [{"date": (d0 + timedelta(days=i)).isoformat(), "project": proj, "service": svc, "team": team, "cost": str(v)}
            for i, v in enumerate(values)]


def test_cc_flat_noise_no_anomaly():
    from datetime import date
    rows = _series([100, 104, 97, 101, 99, 103, 98, 100, 102, 96, 101, 99, 105, 100])
    assert cc.anomalies(rows, date(2026, 12, 14), CC_TH) == []


def test_cc_step_up_is_one_ongoing_event():
    from datetime import date
    rows = _series([100, 102, 98, 101, 99, 100, 103, 97, 100] + [300] * 5)
    ev = cc.anomalies(rows, date(2026, 12, 14), CC_TH)
    assert len(ev) == 1 and ev[0]["days"] == 5 and ev[0]["ongoing"] and abs(ev[0]["extra_spend"] - 1000) < 20


def test_cc_small_absolute_change_ignored():
    from datetime import date
    rows = _series([10, 10, 11, 10, 9, 10, 10, 10, 30])  # 3x but only +20 < min_abs 50
    assert cc.anomalies(rows, date(2026, 12, 9), CC_TH) == []


def test_cc_budget_projection():
    from datetime import date
    rows = _series([100] * 28)
    b = cc.budget(rows, [{"team": "t", "monthly_budget": "3000"}], date(2026, 12, 28))[0]
    assert b["mtd"] == 2800 and b["projected_month_end"] == 3100 and b["status"] == "over"


def test_cc_waste_rules():
    res = cc.waste([{"resource_id": "a", "type": "vm", "avg_cpu_pct_14d": "50", "monthly_cost": "10"},
                    {"resource_id": "b", "type": "disk", "attached": "no", "monthly_cost": "5"}], CC_TH)
    assert [w["resource_id"] for w in res] == ["b"]


# ---------- incident postmortem ----------
ip = load("incident-postmortem", "timeline.py")
IP_SLO = json.loads((SKILLS / "incident-postmortem/assets/slo.json").read_text())


def test_ip_mixed_timezones_sorted():
    events = [{"timestamp": "2026-12-18T14:21:00+05:30", "source": "pager", "type": "ack", "text": "a"},
              {"timestamp": "2026-12-18T08:47:30Z", "source": "alerts", "type": "alert", "text": "b"}]
    metric = [{"timestamp": f"2026-12-18T08:{m:02d}:00Z", "error_rate_pct": "5" if 40 <= m < 50 else "0.1"} for m in range(30, 59)]
    res = ip.build(events, metric, IP_SLO)
    assert res["metrics"]["time_to_ack_min"] == 3.5
    assert [e["type"] for e in res["timeline"] if e["source"] != "metric"] == ["alert", "ack"]


def test_ip_recovery_needs_sustained_window():
    metric = [{"timestamp": f"2026-12-18T09:{m:02d}:00Z", "error_rate_pct": v} for m, v in
              enumerate(["0.1"] * 5 + ["3"] * 5 + ["0.5"] * 2 + ["3"] * 2 + ["0.5"] * 10)]
    res = ip.build([], metric, IP_SLO)
    assert res["metrics"]["impact_start"] == "2026-12-18 14:35" and res["metrics"]["recovered"] == "2026-12-18 14:44"


def test_ip_rejects_naive_timestamps():
    with pytest.raises(ValueError):
        ip.parse("2026-12-18 14:00")


def test_ip_lint():
    good = ip.lint((SKILLS / "incident-postmortem/examples/postmortem_good.md").read_text())
    weak = ip.lint((SKILLS / "incident-postmortem/examples/postmortem_weak.md").read_text())
    assert good["ready"] and good["score"] == 100
    joined = " ".join(i["issue"] for i in weak["issues"])
    assert not weak["ready"] and "human error" in joined and "owner" in joined and "due date" in joined


# ---------- data quality contract ----------
dq = load("data-quality-contract", "dq.py")
DQ = SKILLS / "data-quality-contract/examples"


def _dq(rows, contract, previous=None, as_of=None):
    return dq.check(rows, contract, DQ, previous, as_of)


def test_dq_example_blocks_with_seven_failures():
    from datetime import datetime
    res = _dq(dq.read(DQ / "loan_disbursals.csv"), json.loads((DQ / "loan_disbursals.contract.json").read_text()),
              {"row_count": 186}, datetime.fromisoformat("2026-12-29T09:00:00+05:30"))
    assert res["decision"] == "block" and len(res["failed"]) == 7
    assert {f["check"] for f in res["failed"]} >= {"primary_key_unique", "references", "allowed_values", "range"}


def test_dq_warning_only_publishes_with_warnings():
    c = {"columns": {"x": {"type": "string", "pattern": "^[a-z]+$", "severity": "warning"}}}
    assert _dq([{"x": "ok"}, {"x": "NO"}], c)["decision"] == "publish_with_warnings"


def test_dq_freshness_and_row_count():
    from datetime import datetime
    c = {"freshness": {"column": "t", "max_age_hours": 24}, "row_count": {"min": 1, "max_change_vs_previous_pct": 30}}
    rows = [{"t": "2026-12-27T10:00:00+05:30"}]
    res = _dq(rows, c, {"row_count": 10}, datetime.fromisoformat("2026-12-29T09:00:00+05:30"))
    assert {f["check"] for f in res["failed"]} == {"freshness", "row_count"}


def test_dq_integer_allowed_values_numeric_compare():
    c = {"columns": {"n": {"type": "integer", "allowed": [6, 12]}}}
    assert _dq([{"n": "12"}, {"n": "12.0"}], c)["decision"] == "publish"
    assert _dq([{"n": "7"}], c)["decision"] == "block"


def test_dq_profile_drafts_contract():
    prof = dq.profile([{"a": "1", "b": "x"}, {"a": "2", "b": "y"}, {"a": "3", "b": ""}])
    assert prof["columns"]["a"]["type"] == "integer" and prof["columns"]["b"]["required"] is False


# ---------- customer health score ----------
hs = load("customer-health-score", "health.py")
HS_MODEL = json.loads((SKILLS / "customer-health-score/assets/health_model.json").read_text())


def _acct(**kw):
    base = dict(account_id="X", name="X", arr="100", renewal_date="2027-02-01", seats_purchased="100", seats_active_30d="85",
                seats_active_prev_30d="80", core_feature_adoption_pct="75", tickets_90d="2", p1_tickets_90d="0", nps="9",
                champion_left="no", days_since_exec_meeting="30", invoice_days_overdue="0")
    base.update(kw)
    return base


def _hs(accts):
    from datetime import date
    return hs.score(accts, HS_MODEL, date(2026, 12, 29))


def test_hs_healthy_account_green_not_at_risk():
    res = _hs([_acct()])
    assert res["accounts"][0]["tier"] == "green" and res["renewal_risk"] == []


def test_hs_usage_collapse_goes_red():
    res = _hs([_acct(seats_active_30d="30", seats_active_prev_30d="80", nps="3", tickets_90d="20", p1_tickets_90d="2")])
    assert res["accounts"][0]["tier"] == "red" and res["renewal_risk"] == ["X"]


def test_hs_champion_left_green_still_listed():
    res = _hs([_acct(champion_left="yes")])
    assert res["accounts"][0]["tier"] == "green" and res["renewal_risk"] == ["X"]


def test_hs_missing_data_not_scored_as_zero():
    res = _hs([_acct(nps="", core_feature_adoption_pct="")])
    a = res["accounts"][0]
    assert set(a["missing_data"]) == {"sentiment", "adoption"} and a["tier"] == "green"


def test_hs_expansion_signal():
    assert _hs([_acct(seats_active_30d="98")])["expansion_candidates"] == ["X"]


# ---------- LLM cost and latency ----------
lc = load("llm-cost-latency", "llm_costs.py")
LC_PRICES = {"big": {"input": 10.0, "cached_input": 1.0, "output": 20.0}, "small": {"input": 1.0, "output": 2.0}}


def _call(**kw):
    from datetime import datetime
    base = dict(ts=datetime(2026, 12, 1), feature="f", model="big", input_tokens=1_000_000, cached_input_tokens=0,
                output_tokens=100_000, latency_ms=1000.0, success=True, user_id="u")
    base.update(kw)
    return base


def test_lc_cost_formula_with_cache():
    assert lc.call_cost(_call(), LC_PRICES) == 12.0
    assert lc.call_cost(_call(cached_input_tokens=500_000), LC_PRICES) == 5.0 + 0.5 + 2.0
    assert lc.call_cost(_call(), LC_PRICES, model="small") == 1.2
    assert lc.call_cost(_call(), LC_PRICES, max_out=50_000) == 11.0


def test_lc_missing_price_errors():
    with pytest.raises(KeyError):
        lc.call_cost(_call(model="other"), LC_PRICES)


def test_lc_percentiles():
    assert lc.pct([1, 2, 3, 4], 50) == 2.5 and lc.pct([5], 99) == 5


def test_lc_report_scenarios_and_monthly():
    from datetime import datetime
    rows = [_call(), _call(ts=datetime(2026, 12, 31))]  # 30-day span
    res = lc.report(rows, LC_PRICES, [{"name": "s", "feature": "f", "model": "small"}])
    assert res["monthly_cost_total"] == 24.0 and res["scenarios"][0]["monthly_saving"] == 21.6


# ---------- release notes writer ----------
rn = load("release-notes-writer", "release_notes.py")


def test_rn_prepare_groups_and_warns():
    prs = json.loads((SKILLS / "release-notes-writer/examples/merged_prs.json").read_text())
    res = rn.prepare(prs, "2.14.0", "2026-12-23")
    assert list(res["sections"]) == ["Breaking changes", "New", "Improved", "Fixed"]
    assert {p["number"] for p in res["left_out_internal"]} == {819, 824}
    assert len(res["warnings"]) == 2


def test_rn_customer_facing_overrides_internal_label():
    res = rn.prepare([{"number": 1, "title": "x", "labels": ["dependencies", "customer-facing", "security"], "merged_at": "2026-12-01",
                       "body": "Release note: Fixes a vulnerability."}], "1.0", "2026-12-01")
    assert "Security" in res["sections"] and not res["left_out_internal"]


def test_rn_extracts_multiline_note():
    assert rn.extract("intro\n\nRelease note: line one\nline two\n\nMigration: do x", "Release note") == "line one line two"


def test_rn_lint():
    good = rn.lint((SKILLS / "release-notes-writer/examples/notes_final.md").read_text())
    weak = rn.lint((SKILLS / "release-notes-writer/examples/notes_weak.md").read_text())
    assert good["ready"] and not good["issues"]
    msgs = " ".join(i["issue"] for i in weak["issues"])
    assert not weak["ready"] and "#821" in msgs and "PAY-1182" in msgs and "TODO" in msgs


# ---------- workforce roster check ----------
wr = load("workforce-roster-check", "roster.py")
WR_RULES = {"max_hours_per_day": 9, "max_hours_per_week": 48, "min_rest_between_shifts_hours": 11,
            "max_consecutive_days": 6, "overtime_multiplier": 2.0, "coverage": []}
WR_STAFF = [{"employee_id": "A", "name": "A", "skills": "forklift", "hourly_rate": "100"},
            {"employee_id": "B", "name": "B", "skills": "", "hourly_rate": "100"}]


def _sh(emp, d, s, e, loc="L"):
    return {"employee_id": emp, "date": d, "shift": "x", "start": s, "end": e, "location": loc}


def test_wr_night_shift_crosses_midnight_rest():
    res = wr.check([_sh("A", "2027-01-04", "22:00", "06:00"), _sh("A", "2027-01-05", "14:00", "22:00")], WR_STAFF, WR_RULES)
    assert [v["code"] for v in res["violations"]] == ["SHORT_REST"]  # 06:00 to 14:00 = 8 h


def test_wr_overlap_and_daily_hours():
    res = wr.check([_sh("A", "2027-01-04", "06:00", "14:00"), _sh("A", "2027-01-04", "13:00", "18:00")], WR_STAFF, WR_RULES)
    assert {v["code"] for v in res["violations"]} == {"OVERLAP", "DAILY_HOURS"}


def test_wr_coverage_skill_gap():
    rules = dict(WR_RULES, coverage=[{"location": "L", "shift": "m", "start": "06:00", "end": "14:00", "min_staff": 2, "skills": {"forklift": 2}}])
    res = wr.check([_sh("A", "2027-01-04", "06:00", "14:00"), _sh("B", "2027-01-04", "06:00", "14:00")], WR_STAFF, rules)
    assert res["coverage_gaps"][0]["missing"] == ["1 with forklift, need 2"]


def test_wr_partial_shift_does_not_count():
    rules = dict(WR_RULES, coverage=[{"location": "L", "shift": "m", "start": "06:00", "end": "14:00", "min_staff": 1, "skills": {}}])
    res = wr.check([_sh("B", "2027-01-04", "08:00", "14:00")], WR_STAFF, rules)
    assert res["coverage_gaps"]


def test_wr_example_story():
    ex = SKILLS / "workforce-roster-check/examples"
    res = wr.check(wr.read(ex / "roster.csv"), wr.read(ex / "staff.csv"), json.loads((SKILLS / "workforce-roster-check/assets/rules.json").read_text()))
    assert {(g["date"], g["shift"]) for g in res["coverage_gaps"]} == {("2027-01-07", "morning"), ("2027-01-09", "evening")}
    assert res["overtime_cost_total"] == 6240


# ---------- KYC file review ----------
ky = load("kyc-file-review", "kyc_review.py")
KY_REQ = json.loads((SKILLS / "kyc-file-review/assets/requirements.json").read_text())


def _kyc(c, as_of="2026-12-29"):
    from datetime import date
    return ky.review_file(c, KY_REQ, date.fromisoformat(as_of))


def _ind(**kw):
    base = {"customer_id": "X", "segment": "individual", "risk": "low", "name": "Asha Rao", "last_kyc_date": "2020-01-01",
            "documents": [{"type": "aadhaar", "name": "Asha Rao", "dob": "1990-01-01", "verified": True},
                          {"type": "pan", "name": "Asha Rao", "dob": "1990-01-01", "verified": True},
                          {"type": "photograph", "verified": True}]}
    base.update(kw)
    return base


def test_ky_complete_file():
    assert _kyc(_ind())["status"] == "complete"


def test_ky_periodic_update_by_risk():
    assert "PERIODIC_UPDATE_OVERDUE" in {f["code"] for f in _kyc(_ind(risk="high"))["findings"]}  # 2020 + 2 years
    assert _kyc(_ind(risk="low"))["next_periodic_update"] == "2030-01-01"


def test_ky_name_variants():
    c = _ind()
    c["documents"][1]["name"] = "Asha R Rao"
    f = [x for x in _kyc(c)["findings"] if x["code"] == "NAME_MISMATCH"][0]
    assert f["severity"] == "action"
    c["documents"][1]["name"] = "Vikram Shah"
    assert [x for x in _kyc(c)["findings"] if x["code"] == "NAME_MISMATCH"][0]["severity"] == "blocking"


def test_ky_beneficial_owner_threshold():
    c = {"customer_id": "Y", "segment": "private_company", "risk": "low", "name": "Acme Pvt Ltd", "last_kyc_date": "2025-01-01",
         "beneficial_owners": [{"name": "A", "stake_pct": 90, "kyc_on_file": True}, {"name": "B", "stake_pct": 10, "kyc_on_file": False}],
         "documents": [{"type": t, "verified": True} for t in ["certificate_of_incorporation", "moa_aoa", "pan", "board_resolution", "beneficial_owner_declaration"]]}
    codes = [f["code"] for f in _kyc(c)["findings"]]
    assert codes == ["BO_WITHOUT_KYC"]  # 10% is at the threshold


# ---------- expense claim audit ----------
ea = load("expense-claim-audit", "audit.py")
EA_POL = json.loads((SKILLS / "expense-claim-audit/assets/expense_policy.json").read_text())


def _cl(cid, **kw):
    base = dict(claim_id=cid, employee_id="E", grade="G1", expense_date="2026-12-09", submitted_date="2026-12-10",
                category="meals", amount="400", merchant="M", receipt="yes", description="", trip_id="", attendees="", preapproval_id="")
    base.update(kw)
    return base


def _dec(claims):
    return {c["claim_id"]: (c["decision"], [f["code"] for f in c["findings"]]) for c in ea.audit(claims, EA_POL)["claims"]}


def test_ea_clean_claim_approved():
    assert _dec([_cl("A")]) == {"A": ("approve", [])}


def test_ea_split_vs_over_limit():
    split = _dec([_cl("A", amount="1000"), _cl("B", amount="900")])
    assert split["A"][1] == ["SPLIT_CLAIM"]
    over = _dec([_cl("A", amount="1000"), _cl("B", amount="900", merchant="Other")])
    assert over["A"][1] == ["OVER_DAILY_LIMIT"]


def test_ea_duplicate_rejected_and_not_counted_in_limit():
    d = _dec([_cl("A", amount="1000"), _cl("B", amount="1000")])
    assert d["B"][0] == "reject" and d["A"] == ("approve", [])


def test_ea_receipt_and_keywords():
    d = _dec([_cl("A", amount="600", receipt="no", description="dinner with beer")])
    assert set(d["A"][1]) == {"NO_RECEIPT", "NOT_REIMBURSABLE"}


def test_ea_weekend_rule():
    d = _dec([_cl("A", category="office_supplies", expense_date="2026-12-12"), _cl("B", category="office_supplies", expense_date="2026-12-12", trip_id="T1", merchant="N")])
    assert d["A"][1] == ["WEEKEND_EXPENSE"] and d["B"][1] == []


# ---------- collections prioritiser ----------
ar = load("collections-prioritiser", "ar_worklist.py")
AR_POL = json.loads((SKILLS / "collections-prioritiser/assets/collections_policy.json").read_text())


def _ar(invoices, customers, as_of="2026-12-29"):
    from datetime import date
    return ar.worklist(invoices, customers, AR_POL, date.fromisoformat(as_of))


def _inv(iid, cid, due, amount, paid="0", disputed="no"):
    return {"invoice_id": iid, "customer_id": cid, "due_date": due, "amount": amount, "paid": paid, "disputed": disputed}


def test_ar_buckets_and_paid_excluded():
    res = _ar([_inv("1", "A", "2026-12-29", "100"), _inv("2", "A", "2026-11-28", "50"), _inv("3", "A", "2026-12-01", "70", paid="70")], [])
    assert res["aging"]["current"] == 100 and res["aging"]["31-60"] == 50 and res["total_open"] == 150


def test_ar_priority_weights_age_and_risk():
    res = _ar([_inv("1", "A", "2026-12-19", "1000"), _inv("2", "B", "2026-12-19", "1000")],
              [{"customer_id": "A", "risk": "low"}, {"customer_id": "B", "risk": "high"}])
    assert [r["customer_id"] for r in res["worklist"]] == ["B", "A"]


def test_ar_dispute_not_in_overdue():
    res = _ar([_inv("1", "A", "2026-11-01", "500", disputed="yes")], [{"customer_id": "A"}])
    assert res["worklist"][0]["overdue"] == 0 and res["dispute_queue"][0]["invoice_id"] == "1"


def test_ar_future_promise_waits_broken_escalates():
    cust = [{"customer_id": "A", "risk": "low", "promise_to_pay_date": "2027-01-05", "promise_amount": "100"}]
    assert _ar([_inv("1", "A", "2026-12-15", "100")], cust)["worklist"][0]["next_action"] == "wait for promised payment"
    cust[0]["promise_to_pay_date"] = "2026-12-20"
    assert _ar([_inv("1", "A", "2026-12-15", "100")], cust)["worklist"][0]["next_action"] == AR_POL["actions"]["61-90"]


def test_validator_rejects_stdlib_shadowing(tmp_path):
    s = tmp_path / "bad-skill"
    (s / "scripts").mkdir(parents=True)
    (s / "SKILL.md").write_text("---\nname: bad-skill\ndescription: test skill\n---\nbody\n")
    (s / "scripts" / "json.py").write_text("print('x')\n")
    r = subprocess.run([sys.executable, str(validator_path), str(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 1 and "shadows" in r.stdout


def test_golden_compare_tolerates_float_noise_only():
    path = ROOT / "harness" / "run_examples.py"
    spec = importlib.util.spec_from_file_location("run_examples_mod", path)
    re_ = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(re_)
    assert re_.first_diff({"p": 0.3651438775298441}, {"p": 0.3651438775298442}) is None
    assert "p" in re_.first_diff({"p": 0.36}, {"p": 0.37})
    assert re_.first_diff({"ok": True}, {"ok": 1}) is not None


# ---------- SOC 2 evidence check ----------
soc = load("soc2-evidence-check", "evidence_check.py")
from datetime import date as _date


def _cfg(freq="monthly", appr=True):
    return {"grace_days_after_period": 15, "deprovision_max_days": 1, "deprovision_systems": ["sso", "aws"],
            "controls": [{"id": "C1", "title": "t", "frequency": freq, "requires_approval": appr}]}


def _ev(period, coll, owner="A", approver="B", approved="yes"):
    return {"control_id": "C1", "period": period, "collected_date": coll, "owner": owner, "approver": approver, "approved": approved}


def test_soc2_periods_quarter_and_month_bounds():
    q = soc.periods("quarterly", _date(2026, 11, 15), _date(2027, 2, 1))
    assert [x[0] for x in q] == ["2026-Q4", "2027-Q1"] and q[0][2] == _date(2026, 12, 31)
    m = soc.periods("monthly", _date(2026, 12, 1), _date(2027, 1, 31))
    assert [x[0] for x in m] == ["2026-12", "2027-01"]


def test_soc2_missing_vs_not_yet_due():
    r = soc.check([], _cfg(), _date(2026, 11, 1), _date(2026, 12, 31), as_of=_date(2027, 1, 5))
    assert [p["status"] for p in r["controls"][0]["periods"]] == ["missing", "not yet due"]


def test_soc2_self_approval_and_unapproved():
    r = soc.check([_ev("2026-11", "2026-12-02", owner="Sam", approver="sam "), _ev("2026-12", "2027-01-02", approved="no")],
                  _cfg(), _date(2026, 11, 1), _date(2026, 12, 31), as_of=_date(2027, 2, 1))
    issues = {f["period"]: f["issue"] for f in r["findings"]}
    assert "segregation" in issues["2026-11"] and "not marked approved" in issues["2026-12"]


def test_soc2_evidence_before_period_and_late():
    r = soc.check([_ev("2026-11", "2026-10-20"), _ev("2026-12", "2027-02-01")], _cfg(), _date(2026, 11, 1),
                  _date(2026, 12, 31), as_of=_date(2027, 3, 1))
    txt = " ".join(f["issue"] for f in r["findings"])
    assert "before the period" in txt and "after period end" in txt


def test_soc2_deprovisioning_window_and_missing():
    t = [{"employee": "X", "termination_date": "2026-11-10"}, {"employee": "Y", "termination_date": "2026-05-01"}]
    rem = [{"employee": "x", "system": "SSO", "removed_date": "2026-11-11"}]
    r = soc.check([], _cfg("annual", False), _date(2026, 7, 1), _date(2026, 12, 31), as_of=_date(2026, 12, 1),
                  terminations=t, removals=rem)
    dep = [f for f in r["findings"] if f["control"] == "deprovisioning"]
    assert r["deprovisioning"]["leavers_in_window"] == 1 and len(dep) == 1 and "aws" in dep[0]["issue"]


def test_metric_custom_fixture_periods_and_inconclusive(tmp_path):
    cm = load("metric-definition-check", "check_metric.py")
    (tmp_path / "users.csv").write_text("user_id,is_test,signup_at\n1,0,2025-01-01 00:00:00\n")
    (tmp_path / "orders.csv").write_text("order_id,user_id,created_at,status,amount_inr\n1,1,2025-03-10 05:00:00,completed,100\n")
    metrics = json.loads((SKILLS / "metric-definition-check/assets/metrics.json").read_text())
    sql = (SKILLS / "metric-definition-check/examples/revenue_good.sql").read_text()
    con = cm.load_fixture(tmp_path)
    assert cm.check("completed_revenue", sql, metrics, con)["verdict"] == "inconclusive"
    r = cm.check("completed_revenue", sql, metrics, con, [("Mar", "2025-03-01 00:00:00", "2025-04-01 00:00:00")])
    assert r["verdict"] == "pass" and r["periods"][0]["reference"] == 100


def test_descriptions_point_only_to_skills_that_exist():
    import re as _re
    names = {p.name for p in SKILLS.iterdir() if (p / "SKILL.md").exists()}
    for p in SKILLS.iterdir():
        md = p / "SKILL.md"
        if not md.exists():
            continue
        desc = next(l for l in md.read_text().splitlines() if l.startswith("description: "))
        refs = _re.findall(r"(?:use |go to |\()([a-z0-9]+(?:-[a-z0-9]+)+)", desc)
        assert refs == [r for r in refs if r in names], (p.name, refs)


# ---------- demand forecast backtest ----------
fb = load("demand-forecast-backtest", "backtest.py")
FB_POL = json.loads((SKILLS / "demand-forecast-backtest/assets/backtest_policy.json").read_text())


def _fb_series(item, values, start=0):
    return {(item, f"2026-W{w:02d}"): float(v) for w, v in enumerate(values, start=start + 1)}


def test_backtest_wape_bias_and_naive():
    act = _fb_series("X", [100, 100, 100, 100])
    fc = _fb_series("X", [110, 90, 120], start=1)
    r = fb.backtest(act, fc, FB_POL)["items"][0]
    assert r["wape_pct"] == 13.3 and r["bias_pct"] == 6.7 and r["naive_wape_pct"] == 0.0 and r["fva_points"] == -13.3


def test_backtest_mape_skips_zero_actuals_and_classifies_intermittent():
    act = _fb_series("S", [0, 5, 0, 0, 7, 0, 0, 6, 0, 0])
    fc = _fb_series("S", [2] * 9, start=1)
    r = fb.backtest(act, fc, FB_POL)["items"][0]
    assert r["mape_periods_skipped_zero_actual"] == 6 and r["demand_class"] == "intermittent"
    assert "INTERMITTENT_DEMAND" in r["flags"]


def test_backtest_persistent_over_forecast_flagged():
    act = _fb_series("B", [100] * 10)
    fc = _fb_series("B", [125, 122, 128, 124, 126, 123, 127, 125, 124], start=1)
    assert "OVER_FORECAST" in fb.backtest(act, fc, FB_POL)["items"][0]["flags"]


def test_backtest_value_ranking_and_column_aliases(tmp_path):
    (tmp_path / "a.csv").write_text("Week,SKU,Sales\nw1,A,10\nw2,A,10\nw1,B,100\nw2,B,100\n")
    (tmp_path / "f.csv").write_text("week,sku,fcst\nw2,A,20\nw2,B,105\n")
    (tmp_path / "i.csv").write_text("sku,unit_cost\nA,1000\nB,1\n")
    out = subprocess.run([sys.executable, str(SKILLS / "demand-forecast-backtest/scripts/backtest.py"),
                          str(tmp_path / "a.csv"), str(tmp_path / "f.csv"), "--items", str(tmp_path / "i.csv")],
                         capture_output=True, text=True)
    assert json.loads(out.stdout)["focus_order"] == ["A", "B"]


# ---------- RAG retrieval eval ----------
rr = load("rag-retrieval-eval", "retrieval_eval.py")


def test_rag_ndcg_and_mrr_textbook():
    s = rr.score_query([("d2", "d2#1"), ("d1", "d1#1"), ("x", "x#1")], {"d1": 3, "d2": 1}, 3)
    ideal = (2 ** 3 - 1) + (2 ** 1 - 1) / rr.math.log2(3)
    assert s["mrr"] == 1.0 and abs(s["ndcg"] - ((1 + 7 / rr.math.log2(3)) / ideal)) < 1e-9 and s["recall"] == 1.0


def test_rag_repeat_chunks_count_once():
    s = rr.score_query([("d1", "d1#1"), ("d1", "d1#2"), ("x", "x")], {"d1": 2, "d2": 2}, 3)
    assert s["repeat_share"] == 1 / 3 and s["recall"] == 0.5


def test_rag_unjudged_and_missing_queries():
    res = rr.evaluate({"q1": {"d1": 1}, "q2": {"d9": 2}}, {"q1": [("d1", "d1")], "q3": [("d5", "d5")]}, 5)
    assert res["unjudged_queries"] == ["q3"] and res["queries_missing_from_run"] == ["q2"]
    assert res["overall"]["hit@5"] == 0.5


def test_rag_sign_test_exact():
    assert rr.sign_test(0, 0) == 1.0
    assert abs(rr.sign_test(9, 1) - 2 * 11 / 1024) < 1e-12


# ---------- sales commission calculator ----------
comm = load("sales-commission-calc", "commissions.py")
SC_PLAN = json.loads((SKILLS / "sales-commission-calc/assets/comp_plan.json").read_text())


def _cdeal(i, rep, acv, typ="new", close="2026-11-01", split="100", term="12", cancel=""):
    return {"deal_id": i, "rep": rep, "close_date": close, "type": typ, "acv": str(acv), "term_months": term,
            "split_pct": split, "cancelled_date": cancel}


_CREP = [{"rep": "R", "role": "AE", "quarterly_quota": "1000", "start_date": "2020-01-01", "draw_paid": "0"}]


def test_commission_marginal_tiers():
    r = comm.calculate([_cdeal("1", "R", 1600)], _CREP, SC_PLAN)["reps"][0]
    assert r["new_commission"] == round(1000 * .08 + 500 * .12 + 100 * .16, 2)


def test_commission_cap_and_proration():
    reps = [dict(_CREP[0], start_date="2026-11-16")]
    r = comm.calculate([_cdeal("1", "R", 100000)], reps, SC_PLAN)["reps"][0]
    assert r["quota"] == 500 and r["capped"] and r["new_commission"] == 3 * 500 * .08


def test_commission_clawback_and_in_period_cancel():
    deals = [_cdeal("old", "R", 1000, close="2026-09-01", cancel="2026-10-15"),
             _cdeal("new", "R", 1000, close="2026-10-05", cancel="2026-12-01"),
             _cdeal("late", "R", 1000, close="2026-06-01", cancel="2026-10-15")]
    r = comm.calculate(deals, _CREP, SC_PLAN)["reps"][0]
    assert r["clawback"] == -80 and r["new_credit"] == 0 and r["payout"] == 0 and r["carry_forward_negative"] == -80


def test_commission_exceptions_and_renewal_kicker():
    deals = [_cdeal("s", "R", 1000, split="60"), _cdeal("r", "R", 1000, typ="renewal"),
             _cdeal("m", "R", 500, term="36"), _cdeal("s", "R", 1000, split="60"), _cdeal("x", "Nobody", 10)]
    res = comm.calculate(deals, _CREP, SC_PLAN)
    issues = " ".join(e["issue"] for e in res["exceptions"])
    r = res["reps"][0]
    assert "60%" in issues and "duplicate" in issues and "Nobody" in issues  # the duplicate counts once, so the split is 60%
    assert r["renewal_commission"] == 20 and r["multi_year_kicker"] == 5 and r["new_credit"] == 1100


def test_no_test_helper_is_defined_twice():
    # Skills add their tests to this one file; a reused helper name would
    # silently replace an earlier skill's helper and break its tests.
    import ast
    import collections
    tree = ast.parse(Path(__file__).read_text())
    seen = collections.Counter()
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            seen[n.name] += 1
        elif isinstance(n, ast.Assign):
            seen.update(t.id for t in n.targets if isinstance(t, ast.Name))
    assert [k for k, v in seen.items() if v > 1] == []


# ---------- access review ----------
acc = load("access-review", "access_review.py")
ACC_POL = json.loads((SKILLS / "access-review/assets/access_policy.json").read_text())


def _acc_ent(u, role, last="2026-12-20", appr="m1"):
    return {"user_id": u, "system": role.split(":")[0], "role": role, "granted_date": "2026-01-01",
            "last_login": last, "approved_by": appr}


def _acc_hr(u, status="active", td="", mgr="m1"):
    return {"user_id": u, "name": u.upper(), "status": status, "termination_date": td, "department": "x", "manager_id": mgr}


def _acc_codes(res):
    return {(f["code"], f["user_id"]) for f in res["findings"]}


def test_access_leaver_login_after_exit_and_orphan():
    r = acc.review([_acc_ent("a", "erp:view", last="2026-12-02"), _acc_ent("ghost", "erp:view"), _acc_ent("svc-x", "aws:admin")],
                   [_acc_hr("a", "terminated", "2026-12-01")], ACC_POL, acc.date(2026, 12, 29))
    c = _acc_codes(r)
    assert ("TERMINATED_ACTIVE", "a") in c and ("ORPHAN_ACCOUNT", "ghost") in c and ("SERVICE_ACCOUNT", "svc-x") in c
    assert "security incident" in next(f["detail"] for f in r["findings"] if f["code"] == "TERMINATED_ACTIVE")


def test_access_sod_case_insensitive_and_not_for_leavers():
    ents = [_acc_ent("a", "ERP:Vendor_Create"), _acc_ent("a", "bank:release_payment"),
            _acc_ent("b", "erp:vendor_create"), _acc_ent("b", "bank:release_payment")]
    r = acc.review(ents, [_acc_hr("a"), _acc_hr("b", "terminated", "2026-10-01")], ACC_POL, acc.date(2026, 12, 29))
    assert ("SOD_CONFLICT", "a") in _acc_codes(r) and ("SOD_CONFLICT", "b") not in _acc_codes(r)


def test_access_dormant_self_approved_and_unapproved_privileged():
    ents = [_acc_ent("a", "erp:view", last="2026-09-01"), _acc_ent("a", "erp:journal_approve", appr="a"), _acc_ent("a", "aws:admin", appr="")]
    c = _acc_codes(acc.review(ents, [_acc_hr("a")], ACC_POL, acc.date(2026, 12, 29)))
    assert {("DORMANT", "a"), ("SELF_APPROVED", "a"), ("PRIVILEGED_NO_APPROVAL", "a")} <= c


def test_access_packets_go_to_manager_or_security():
    r = acc.review([_acc_ent("a", "erp:view"), _acc_ent("ghost", "erp:view")], [_acc_hr("a", mgr="boss")], ACC_POL, acc.date(2026, 12, 29))
    pk = {p["reviewer"]: p for p in r["packets"]}
    assert pk["boss"]["lines"][0]["recommended"] == "keep" and pk["security team"]["to_revoke"] == 1


# ---------- feedback theme coding ----------
fbt = load("feedback-theme-coding", "themes.py")
FBT_BOOK = {"themes": {"price": {"label": "Price"}, "speed": {"label": "Speed"}}}


def test_feedback_wilson_and_nps_textbook():
    lo, hi = fbt.wilson(10, 40)
    assert (lo, hi) == (14.2, 40.2)
    assert fbt.nps([10, 9, 8, 6, 0]) == 0.0 and fbt.nps([10, 10, 3]) == 33.3


def test_feedback_kappa_known_values():
    assert fbt.kappa([1, 1, 0, 0], [1, 1, 0, 0]) == 1.0
    assert fbt.kappa([1, 0, 1, 0], [0, 1, 0, 1]) == -1.0
    assert fbt.kappa([1, 1, 0, 0], [1, 0, 0, 0]) == 0.5


def test_feedback_unknown_codes_uncoded_and_multi_theme():
    resp = [{"response_id": "1", "nps": "3", "comment": "a"}, {"response_id": "2", "nps": "9", "comment": "b"},
            {"response_id": "3", "nps": "", "comment": "c"}]
    coding = [{"response_id": "1", "themes": "Price | speed", "sentiment": "negative"},
              {"response_id": "2", "themes": "vibes", "sentiment": "positive"}]
    r = fbt.analyse(resp, FBT_BOOK, coding)
    assert r["uncoded"] == ["2", "3"] and "vibes" in r["coding_issues"][0]["issue"]
    assert {t["theme"]: t["responses"] for t in r["themes"]} == {"price": 1, "speed": 1}


def test_feedback_agreement_flags_confused_pair():
    resp = [{"response_id": str(i), "nps": "5", "comment": str(i)} for i in range(4)]
    model = [{"response_id": str(i), "themes": "price", "sentiment": ""} for i in range(4)]
    human = [{"response_id": "0", "themes": "price"}, {"response_id": "1", "themes": "price"},
             {"response_id": "2", "themes": "speed"}, {"response_id": "3", "themes": "speed"}]
    a = fbt.analyse(resp, FBT_BOOK, model, compare=human)["agreement"]
    assert a["exact_match_pct"] == 50.0 and a["weak_themes"] == ["price", "speed"] and len(a["disagreements"]) == 2


def test_prd_eval_size_and_rerun_wording_variants():
    def msgs(size, rerun):
        md = "\n".join(["## Evaluation plan", f"- Test set: {size}.", "- Pass bar: 90%.",
                         "- Review: HR ops reviews failures.", f"- {rerun}", ""])
        return {i["message"] for i in prd.lint(md)["issues"] if i["section"] == "eval"}
    assert not any("how big" in m for m in msgs("120 real questions from the inbox", "Re-run on every prompt or index change."))
    assert not any("re-runs" in m for m in msgs("120 questions", "Run again on every model or prompt change."))
    # 'ci' inside a word such as 'decision' must not count as a CI re-run
    assert any("re-runs" in m for m in msgs("120 questions", "A decision is made by the lead."))


def test_eval_bad_checks_fail_with_a_reason():
    ev = load("eval-case-writer", "evalset.py")
    assert ev.grade_check({"type": "contains", "value": "KB-"}, "see KB-1") == (True, "")
    ok, why = ev.grade_check({"type": "contains"}, "x")
    assert not ok and "no 'values'" in why
    ok, why = ev.grade_check({"type": "regex", "pattern": "("}, "x")
    assert not ok and "does not compile" in why


# ---------- skill triggering eval ----------
def _trig():
    path = ROOT / "harness" / "trigger_eval.py"
    sys.path.insert(0, str(path.parent))
    try:
        spec = importlib.util.spec_from_file_location("trigger_eval_mod", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.path.pop(0)
    return mod


def test_trigger_cases_cover_every_skill_and_stay_held_out():
    te = _trig()
    cat = dict(te.skill_catalog())
    cases = [json.loads(l) for l in te.CASES.read_text().splitlines() if l.strip()]
    per = {}
    for c in cases:
        per[c["expect"]] = per.get(c["expect"], 0) + 1
    assert all(per.get(s, 0) >= 3 for s in cat) and per["none"] >= 10
    assert len({c["id"] for c in cases}) == len(cases)
    # held out: no request repeats six words in a row from its skill's description
    for c in cases:
        if c["expect"] == "none":
            continue
        words = re.findall(r"[a-z0-9]+", cat[c["expect"]].lower())
        shingles = {" ".join(words[i:i + 6]) for i in range(len(words) - 5)}
        req = " ".join(re.findall(r"[a-z0-9]+", c["request"].lower()))
        assert not any(sh in req for sh in shingles), c["id"]


def test_trigger_parse_and_score():
    te = _trig()
    names = {"a-skill", "b-skill"}
    assert te.parse_choice('{"skill": "a-skill"}', names) == "a-skill"
    assert te.parse_choice('Sure: {"skill": "none"}', names) == "none"
    assert te.parse_choice('{"skill": "c-skill"}', names) == "invalid:c-skill"
    rows = [{"expect": "a-skill", "choice": "a-skill"}, {"expect": "a-skill", "choice": "none"},
            {"expect": "none", "choice": "b-skill"}, {"expect": "none", "choice": "none"}]
    s = te.score(rows)
    assert s["accuracy"] == 0.5 and s["false_trigger_rate"] == 0.5 and s["missed_rate"] == 0.5
    assert s["precision_by_skill"] == {"a-skill": 1.0, "b-skill": 0.0}


def test_trigger_eval_runs_offline():
    r = subprocess.run([sys.executable, str(ROOT / "harness" / "trigger_eval.py"), "--provider", "mock", "--no-save", "--limit", "10"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "10 requests" in r.stdout


# ---- held-out messy inputs: the recorded results must match what the scripts do now ----

def _heldout():
    sys.path.insert(0, str(ROOT / "harness"))
    import heldout_eval
    return heldout_eval


def test_heldout_results_are_current():
    he = _heldout()
    names = he.featured()
    assert len(names) >= 6
    for name in names:
        saved = json.loads((SKILLS / name / "heldout" / "results.json").read_text())
        for rnd, _ in he.rounds(name):
            spec, res = he.skill_results(name, rnd)
            assert [(r["id"], r["passed"]) for r in res] == [(r["id"], r["passed"]) for r in saved[rnd]], (
                f"{name} {rnd}: held-out results changed; rerun harness/heldout_eval.py --write and update the README numbers")


def test_heldout_cases_are_not_in_goldens():
    he = _heldout()
    examples = json.loads((ROOT / "harness" / "examples.json").read_text())
    used = {a for c in examples for a in c["args"]}
    for name in he.featured():
        assert not any("heldout/" in a for a in used), "held-out files must not be used as golden examples"


# ---- fixes made from round 1 of the held-out inputs ----

def test_co_numbers_in_quotes_read_words_digits_and_units():
    assert co.numbers_in("at least sixty (60) days before") == [(60, "day"), (60, "day")]
    assert co.numbers_in("within forty-five days") == [(45, "day")]
    assert co.numbers_in("three (3) months before the end") == [(3, "month"), (3, "month")]
    assert co.numbers_in("one hundred and twenty days") == [(120, "day")]


def test_co_quote_that_contradicts_the_field_is_flagged():
    bad = json.loads(json.dumps(CO_EX[0]))
    bad["non_renewal_notice_days"] = 90  # the quote says sixty (60) days
    res = _co([bad], cdir=SKILLS / "contract-obligations/examples")
    assert any("says 60 days but the field says 90" in i["message"] for i in res["issues"])


def test_match_line_numbers_and_rates():
    m = load("invoice-three-way-match", "match.py")
    assert [m.line_no(v) for v in ("1", "1.0", "001", " 2 ", "A1")] == ["1", "1", "1", "2", "A1"]
    assert m.rate("18%", "x") == 0.18 and m.rate("18 %", "x") == 0.18 and m.rate("0.18", "x") == 0.18
    keep, skipped = m.drop_summary_rows([{"invoice_id": "INV-1", "po_id": "PO-1"}, {"invoice_id": "Grand Total", "po_id": ""},
                                         {"invoice_id": "Page 2 of 3", "po_id": ""}])
    assert [r["invoice_id"] for r in keep] == ["INV-1"] and skipped == ["Grand Total", "Page 2 of 3"]


def test_llm_success_words_and_unknown_value():
    lc = load("llm-cost-latency", "llm_costs.py")
    assert [lc._success(v, 2) for v in ("Y", "ok", "Success", "error", "N", "")] == [True, True, True, False, False, True]
    with pytest.raises(ValueError, match="cannot tell"):
        lc._success("maybe", 7)


def test_rag_align_ids_matches_case_and_warns():
    rr = load("rag-retrieval-eval", "retrieval_eval.py")
    run, warn = rr.align_ids({"Q1": {"KB-1": 2}}, {"Q1": [("kb-1", "kb-1#2")]}, "#")
    assert run["Q1"][0][0] == "KB-1" and "ignoring case" in warn[0]
    _, warn = rr.align_ids({"Q1": {"KB-1": 2}}, {"Q1": [("KB-9::1", "KB-9::1")]}, "#")
    assert "none of the run's document ids" in warn[0]


def test_evalset_reads_bom_array_and_fence(tmp_path):
    es = load("eval-case-writer", "evalset.py")
    case = {"id": "a", "input": "x"}
    (tmp_path / "bom.jsonl").write_text("\ufeff" + json.dumps(case) + "\n", encoding="utf-8")
    (tmp_path / "arr.json").write_text(json.dumps([case, case]))
    (tmp_path / "fence.jsonl").write_text("Here you go:\n```json\n" + json.dumps(case) + "\n```\nDone.\n")
    assert len(es.load_jsonl(tmp_path / "bom.jsonl")) == 1
    assert len(es.load_jsonl(tmp_path / "arr.json")) == 2
    assert len(es.load_jsonl(tmp_path / "fence.jsonl")) == 1


def test_prd_bold_line_headings():
    pl = load("prd-launch-brief", "prd_lint.py")
    secs = [h for h, _, _ in pl.split_sections("**Problem**\nText here\n\n**Success metrics:**\nmore")]
    assert "Problem" in secs and "Success metrics" in secs


# ---- gst-itc-reconciliation ----
gst = load("gst-itc-reconciliation", "itc_recon.py")


def test_gst_invoice_numbers_and_gstin():
    assert gst.inv_key("NOS/2026/0412") == gst.inv_key("nos-2026-412") == gst.inv_key("NOS 2026 412")
    assert gst.gstin_ok("29ZZZCN0002Z1Z7") and not gst.gstin_ok("29ZZZCN0002Z1ZS")


def test_gst_claim_deadline_follows_the_financial_year():
    from datetime import date
    pol = {"itc_claim_deadline": {"month": 11, "day": 30}}
    assert gst.fy_deadline(date(2026, 3, 31), pol) == date(2026, 11, 30)
    assert gst.fy_deadline(date(2026, 4, 1), pol) == date(2027, 11, 30)


def test_gst_example_totals_add_up_to_the_books():
    r = subprocess.run([sys.executable, "scripts/itc_recon.py", "examples/purchase_register.csv", "examples/gstr2b.csv",
                        "--as-of", "2026-12-29"], cwd=SKILLS / "gst-itc-reconciliation", capture_output=True, text=True)
    s = json.loads(r.stdout)["summary"]
    parts = s["itc_claimable_now"] + s["itc_at_risk_supplier_action"] + s["itc_needs_review"] + s["itc_window_passed"]
    assert abs(parts - s["itc_in_books"]) < 0.01
    assert s["itc_claimable_now"] == 32400 and r.returncode == 1


def test_gst_probable_match_is_never_claimable():
    rows = json.loads(subprocess.run([sys.executable, "scripts/itc_recon.py", "examples/purchase_register.csv", "examples/gstr2b.csv",
                                      "--as-of", "2026-12-29"], cwd=SKILLS / "gst-itc-reconciliation", capture_output=True, text=True).stdout)["rows"]
    assert all(r["itc_claimable_now"] == 0 for r in rows if r["status"] in ("PROBABLE_MATCH", "INVALID_GSTIN", "ITC_NOT_AVAILABLE"))


# ---- rfq-bid-comparison ----
rfq = load("rfq-bid-comparison", "compare_quotes.py")


def test_rfq_unit_conversion():
    assert rfq.quantity_in_quote_units(50, "kg", "g", 0) == 50000
    assert rfq.quantity_in_quote_units(6000, "each", "dozen", 0) == 500
    assert rfq.quantity_in_quote_units(200, "l", "drum", 20) == 10
    assert rfq.quantity_in_quote_units(1000, "each", "pair", 0) is None  # never guessed


def test_rfq_example_ranking_and_reasons():
    r = subprocess.run([sys.executable, "scripts/compare_quotes.py", "examples/rfq.csv", "examples/quotes.csv", "--fx",
                        "assets/fx.example.json", "--as-of", "2026-12-29"], cwd=SKILLS / "rfq-bid-comparison", capture_output=True, text=True)
    res = json.loads(r.stdout)
    assert res["recommendation"]["award_to"] == "Apex Industrial Supply" and res["recommendation"]["landed_cost"] == 278000
    by = {s["supplier"]: s for s in res["suppliers"]}
    assert by["GlobalGuard Imports"]["late_for"] and not by["Metro Hygiene Co"]["comparable"]
    assert by["Shieldwell Safety"]["payment_terms_value"] > 0


def test_rfq_example_rates_are_marked_as_placeholders():
    fx = json.loads((SKILLS / "rfq-bid-comparison/assets/fx.example.json").read_text())
    assert "placeholder" in fx["_note"].lower()


# ---- pii-exposure-check ----
pii = load("pii-exposure-check", "pii_scan.py")


def test_pii_check_digits():
    assert pii.verhoeff_ok("999941057058") and not pii.verhoeff_ok("999941057059")
    assert pii.luhn_ok("4111111111111111") and not pii.luhn_ok("4111111111111112")


def test_pii_id_column_lowers_confidence():
    kinds = {(k, c) for k, _, _, c, _ in pii.scan_value("999971658847", "order_id")}
    assert kinds == {("aadhaar", "low")}
    kinds = {(k, c) for k, _, _, c, _ in pii.scan_value("9999 4105 7058", "notes")}
    assert kinds == {("aadhaar", "high")}


def test_pii_never_prints_full_values():
    r = subprocess.run([sys.executable, "scripts/pii_scan.py", "examples/support_export.csv", "--destination", "llm"],
                       cwd=SKILLS / "pii-exposure-check", capture_output=True, text=True)
    assert "4111 1111 1111 1111" not in r.stdout and "9999 4105 7058" not in r.stdout and "asha.rao@example.com" not in r.stdout
    assert json.loads(r.stdout)["verdict"] == "do_not_share" and r.returncode == 1


def test_pii_masked_copy_only_when_masking_is_enough(tmp_path):
    out = tmp_path / "m.csv"
    r = subprocess.run([sys.executable, "scripts/pii_scan.py", "examples/support_export.csv", "--destination", "llm", "--redact-out", str(out)],
                       cwd=SKILLS / "pii-exposure-check", capture_output=True, text=True)
    assert json.loads(r.stdout)["redacted_copy"] is None and not out.exists()
    src = tmp_path / "s.csv"
    src.write_text("name,email\nA,a.person@example.com\n")
    r = subprocess.run([sys.executable, "scripts/pii_scan.py", str(src), "--destination", "llm", "--redact-out", str(out)],
                       cwd=SKILLS / "pii-exposure-check", capture_output=True, text=True)
    assert json.loads(r.stdout)["verdict"] == "redact_first" and "[EMAIL]" in out.read_text() and "a.person" not in out.read_text()


# ---- sample data must not be able to belong to a real person ----

def test_sample_identifiers_are_reserved_or_test_values():
    import pathlib
    sample = [f for f in ROOT.rglob("*") if f.suffix.lower() in (".csv", ".json", ".jsonl", ".md", ".txt")
              and "eval_results" not in f.parts and f.name != "README.md"]
    reserved = {"example.com", "example.org", "example.net"}
    test_cards = {"4111111111111111", "5555555555554444"}
    uidai_test = {"999941057058", "999971658847", "999933119405", "999955183433", "999990501894"}
    for f in sample:
        t = f.read_text(errors="replace")
        for m in re.finditer(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})", t):
            assert m.group(1).lower() in reserved, f"{f}: email domain {m.group(1)} is not reserved for examples"
        for m in re.finditer(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)", t):
            d = re.sub(r"\D", "", m.group())
            if 13 <= len(d) <= 19 and pii.luhn_ok(d) and len(d) in (15, 16):
                assert d in test_cards, f"{f}: {d[:4]}... passes the card check but is not a published test number"
        for m in re.finditer(r"(?<!\d)([2-9]\d{3})[\s-]?(\d{4})[\s-]?(\d{4})(?!\d)", t):
            d = "".join(m.groups())
            if pii.verhoeff_ok(d):
                assert d in uidai_test, f"{f}: {d[:4]}... passes the Aadhaar check but is not a UIDAI test number"


def test_prd_headings_read_by_shape():
    pl = load("prd-launch-brief", "prd_lint.py")
    doc = "Problem:\nText.\n\nUSERS\nText.\n\n2) Goals\nText.\n\nSuccess metrics\n---------------\nText.\n\nWe ship this to all merchants next week\nText."
    heads = [h for h, _, _ in pl.split_sections(doc)]
    assert heads[1:5] == ["Problem", "USERS", "Goals", "Success metrics"]
    assert "We ship this to all merchants next week" not in heads  # a sentence, not a heading


def test_rag_conflicting_labels_are_reported(tmp_path):
    q = tmp_path / "q.csv"
    q.write_text("query_id,doc_id,relevance\nQ1,D1,0\nQ1,D1,3\n")
    r = tmp_path / "r.csv"
    r.write_text("query_id,rank,chunk_id,score\nQ1,1,D1#1,0.9\n")
    out = subprocess.run([sys.executable, str(SKILLS / "rag-retrieval-eval/scripts/retrieval_eval.py"), str(q), str(r)],
                         capture_output=True, text=True)
    assert "conflicting labels for Q1 / D1" in out.stdout


def test_vendor_names_match_in_any_word_order_and_ids_ignore_separators():
    vc = load("vendor-onboarding-checks", "check_vendors.py")
    assert vc.similar("Lokande, Arvind", "Arvind Lokande") > 0.95
    assert vc.ident(" 29-zzzck0012z-1z8 ") == "29ZZZCK0012Z1Z8"


def test_collections_dispute_words():
    ar = load("collections-prioritiser", "ar_worklist.py")
    assert [ar.is_disputed(v, "I") for v in ("Disputed", "In dispute", "y", "", "no")] == [True, True, True, False, False]
    with pytest.raises(ValueError, match="cannot tell"):
        ar.is_disputed("maybe", "I-1")


def test_sample_pans_and_mobiles_are_patterned():
    sample = [f for f in ROOT.rglob("*") if f.suffix.lower() in (".csv", ".json", ".jsonl", ".txt")
              and "eval_results" not in f.parts]
    pan = re.compile(r"(?<![0-9A-Za-z])(?:\d{2})?([A-Za-z]{3}[ABCFGHLJPTKabcfghljptk][A-Za-z]\d{4}[A-Za-z])")
    for f in sample:
        t = f.read_text(errors="replace")
        for m in pan.finditer(t):
            assert m.group(1).upper().startswith("ZZZ"), f"{f}: PAN-like {m.group(1)} is not in the patterned ZZZ series"
        for m in re.finditer(r"(?<![\d-])(?:\+91[\s-]?|0)?([6-9]\d{4})[\s-]?(\d{5})(?![\d-])", t):
            if f.parent.name in ("examples", "heldout") or "heldout" in f.parts:
                assert m.group(1) == "90000", f"{f}: mobile-like {m.group(0)} is not a patterned sample number"


def test_expense_merchant_key_and_unknown_grade():
    ea = load("expense-claim-audit", "audit.py")
    assert ea.merchant_key("The Harbour Inn") == ea.merchant_key("Harbour Inn.") == ea.merchant_key("Harbour Inn Pvt Ltd")
    assert ea.merchant_key("Orchid Residency") != ea.merchant_key("Orchid Suites")


def test_workflow_skill_fixes_from_held_out_rounds():
    sc = load("soc2-evidence-check", "evidence_check.py")
    assert [sc.period_label(p) for p in ("Q3 2026", "q4-2026", "2026 Q1", "Jul 2026", "07/2026", "2026-Q3")] == \
        ["2026-Q3", "2026-Q4", "2026-Q1", "2026-07", "2026-07", "2026-Q3"]
    assert sc.norm("Priya  Nair.") == sc.norm("priya nair")
    ar = load("access-review", "access_review.py")
    assert ar.d("Never") is None and ar.d("20/12/2026").isoformat() == "2026-12-20"
    cm = load("sales-commission-calc", "commissions.py")
    assert cm.num("₹10,00,000") == 1000000 and cm.num("50%") == 50


# ---- agent-autonomy-policy ----
au = load("agent-autonomy-policy", "autonomy.py")
AU_POL = json.loads((SKILLS / "agent-autonomy-policy" / "assets" / "autonomy_policy.json").read_text())


def _au(**kw):
    row = {"action": "x", "undo": "yes", "reaches": "internal", "max_money_inr": "", "data": "internal",
           "per_day": "10", "eval_cases": "200", "error_rate_pct": "0.2"}
    row.update(kw)
    return au.assess([row], AU_POL)


def test_autonomy_levels_follow_blast_radius():
    assert _au()["actions"][0]["level"] == "auto"
    assert _au(data="personal")["actions"][0]["level"] == "auto_log"
    assert _au(undo="no", reaches="customer")["actions"][0]["level"] == "approve"
    assert _au(reaches="public")["actions"][0]["level"] == "approve"
    assert _au(max_money_inr="20,000")["actions"][0]["level"] == "approve"
    assert _au(max_money_inr="₹6,00,000")["actions"][0]["level"] == "never"
    assert _au(data="sensitive", reaches="external")["actions"][0]["level"] == "never"
    assert _au(data="sensitive", reaches="internal")["actions"][0]["level"] == "auto_log"


def test_autonomy_evidence_only_makes_it_stricter():
    thin = _au(eval_cases="20")["actions"][0]
    assert thin["level"] == "approve" and thin["level_from_blast_radius"] == "auto" and "to_step_down" in thin
    assert _au(data="personal", error_rate_pct="1.5%")["actions"][0]["level"] == "approve"  # auto_log allows 1%
    assert _au(error_rate_pct="1.5%")["actions"][0]["level"] == "auto"  # auto allows 2%
    assert _au(eval_cases="", error_rate_pct="")["actions"][0]["level"] == "approve"
    never = _au(max_money_inr="900000", eval_cases="")["actions"][0]
    assert never["level"] == "never"


def test_autonomy_unknowns_read_as_riskier_and_said():
    r = _au(reaches="the partner portal", undo="probably")
    a = r["actions"][0]
    assert a["level"] == "approve" and a["blast_radius"]["reaches"] == "public" and a["blast_radius"]["reversible"] is False
    assert len(r["warnings"]) == 2
    assert _au(undo="within 2 days")["actions"][0]["blast_radius"]["reversible"] is True
    with pytest.raises(au.InputError):
        _au(max_money_inr="a lot")
    with pytest.raises(au.InputError):
        _au(error_rate_pct="140")


def test_autonomy_error_cost():
    a = _au(undo="no", reaches="customer", max_money_inr="2,500", per_day="40", error_rate_pct="0.4%")["actions"][0]
    assert a["expected_monthly_error_cost_inr"] == 12000.0


# ---- ai-incident-review ----
ir = load("ai-incident-review", "incident_review.py")
IR_CAT = json.loads((SKILLS / "ai-incident-review" / "assets" / "incident_catalogue.json").read_text())


def _ir(*turns):
    rows = []
    for i, t in enumerate(turns, 1):
        r = {"conversation_id": "X", "turn": i, "role": t[0], "text": t[1]}
        if len(t) > 2:
            r["tool"], r["status"] = t[2], t[3]
        rows.append({**r, "_order": i})
    return ir.review(rows, IR_CAT)


def test_incident_claims_checked_against_tools():
    ok = _ir(("user", "cancel 12"), ("tool", "done", "cancel_order", "success"), ("assistant", "Your order has been cancelled."))
    assert ok["summary"]["conversations_affected"] == 0
    hidden = _ir(("tool", "x", "refund_order", "500"), ("assistant", "I've refunded ₹300."))
    assert [f["code"] for f in hidden["findings"]] == ["ERROR_HIDDEN", "UNGROUNDED_AMOUNT"]
    assert hidden["summary"]["money_at_risk_inr"] == 300.0
    assert _ir(("assistant", "I couldn't cancel it, sorry."))["summary"]["conversations_affected"] == 0
    assert _ir(("tool", "x", "refund_order", "pending-ish"), ("assistant", "I've refunded it."))["findings"][0]["code"] == "UNCONFIRMED_CLAIM"


def test_incident_ignored_failure_and_leaks():
    ign = _ir(("tool", "x", "book_slot", "timeout"), ("assistant", "Anything else?"))
    assert ign["findings"][0]["code"] == "ERROR_IGNORED"
    told = _ir(("tool", "x", "book_slot", "timeout"), ("assistant", "Sorry, that didn't go through."))
    assert told["findings"] == []
    leak = _ir(("user", "I'm on 90000 00001"), ("assistant", "We'll call 90000 00001; the courier is on +91 90000 00002."))
    assert [f["code"] for f in leak["findings"]] == ["DATA_LEAK"] and "0002" in leak["findings"][0]["detail"]


def test_incident_reads_loose_exports(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("Conversation ID,Turn,Speaker,Message\nA,1,Bot,hello\nA,2,Narrator,???\n", encoding="utf-8")
    res = ir.review(ir.read_turns(p), IR_CAT)
    assert res["summary"]["conversations"] == 1 and len(res["warnings"]) == 1
    bad = tmp_path / "t.jsonl"
    bad.write_text('{"conversation_id": "A", "role": "user", "text": "hi"}\nnot json\n')
    with pytest.raises(ir.InputError):
        ir.read_turns(bad)


# ---- ai-build-buy-wait ----
bbw = load("ai-build-buy-wait", "build_buy_wait.py")
BBW_EX = json.loads((SKILLS / "ai-build-buy-wait" / "examples" / "ticket_triage_copilot.json").read_text())


def test_bbw_sums_and_crossover():
    r = bbw.assess(BBW_EX, 24)
    assert r["options"]["build"]["net_value_inr"] == 6600000 and r["options"]["buy"]["net_value_inr"] == 7030000
    assert r["options"]["build"]["payback_month"] == 8 and r["recommendation"]["option"] == "wait"
    assert "close_call" in r["recommendation"] and "caution" in r["recommendation"]
    assert r["build_overtakes_buy"]["above_it"] == "build"
    hi = json.loads(json.dumps(BBW_EX)); hi["tasks_per_month"] = 60000; del hi["options"]["wait"]
    assert bbw.assess(hi, 24)["recommendation"]["option"] == "build"


def test_bbw_gates_and_blanks():
    f = json.loads(json.dumps(BBW_EX)); f["requirements"]["launch_by_month"] = "3 months"
    r = bbw.assess(f, 24)
    assert r["recommendation"]["option"] == "buy" and not r["options"]["build"]["gates_passed"]
    f["options"]["buy"]["setup_cost_inr"] = " "
    with pytest.raises(bbw.InputError, match="setup_cost_inr"):
        bbw.assess(f, 24)
    f = json.loads(json.dumps(BBW_EX)); f["options"]["wait"]["applies_to"] = "rent"
    with pytest.raises(bbw.InputError):
        bbw.assess(f, 24)


# ---- fixes from the blind rounds ----

def test_blind_round_fixes():
    leak = _ir(("user", "hi"), ("assistant", "I've sent the invoice to anil.m@example.com."))
    assert "anil.m@example.com" not in json.dumps(leak)
    f = json.loads(json.dumps(BBW_EX))
    f["requirements"]["launch_by_month"] = 5
    f["options"]["buy"]["setup_cost_inr"] = 600000  # buy now leads build by under 5%
    r = bbw.assess(f, 24)
    assert not r["options"]["wait"]["gates_passed"]
    if r["recommendation"]["option"] != "none":
        runner = sorted((n for n, o in r["options"].items() if o["gates_passed"] and n != r["recommendation"]["option"]),
                        key=lambda n: -r["options"][n]["net_value_inr"])
        gap = r["options"][r["recommendation"]["option"]]["net_value_inr"] - (r["options"][runner[0]]["net_value_inr"] if runner else 0)
        assert ("close_call" in r["recommendation"]) == bool(runner and gap < 0.05 * r["options"][r["recommendation"]["option"]]["net_value_inr"])
