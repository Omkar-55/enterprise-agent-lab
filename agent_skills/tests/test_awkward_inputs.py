"""Awkward inputs for the most used skills: empty files, header-only files,
missing columns, blank cells, mixed currencies. A script may refuse an input,
but it must say why in one line (exit 2, "error: ...") and never crash."""
import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CASES = {c["id"]: c for c in json.loads((ROOT / "harness" / "examples.json").read_text())}
TARGETS = ["ap_three_way", "vendor_checks", "ar_worklist", "customer_health", "bank_salaried", "expense_audit",
           "pipeline_q4", "supply_chain_daily", "cloud_cost_week", "triage_queue", "commissions_q4"]


def _rows(p):
    return list(csv.reader(p.read_text(encoding="utf-8-sig").splitlines()))


def _variants(rows):
    hdr = rows[0]
    yield "empty", None
    yield "header_only", [hdr]
    yield "missing_first_column", [hdr[1:]] + [r[1:] for r in rows[1:]]
    blank = [hdr] + [list(r) for r in rows[1:]]
    if len(blank) > 1:
        blank[1] = [""] * len(hdr)
    yield "blank_row_values", blank
    yield "extra_unknown_column", [hdr + ["notes"]] + [r + ["x"] for r in rows[1:]]


def _run_variant(case, target, rows, tmp_path):
    src = ROOT / "skills" / case["skill"]
    dst = tmp_path / case["skill"]
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
    p = dst / target
    if rows is None:
        p.write_text("")
    else:
        with open(p, "w", newline="") as f:
            csv.writer(f).writerows(rows)
    return subprocess.run([sys.executable, *case["args"]], cwd=dst, capture_output=True, text=True, timeout=60)


PARAMS = []
for cid in TARGETS:
    c = CASES[cid]
    for t in [a for a in c["args"] if a.endswith(".csv")]:
        for name, _ in _variants(_rows(ROOT / "skills" / c["skill"] / t)):
            PARAMS.append((cid, t, name))


@pytest.mark.parametrize("cid,target,variant", PARAMS, ids=[f"{a}-{Path(b).stem}-{c}" for a, b, c in PARAMS])
def test_no_crash_on_awkward_input(cid, target, variant, tmp_path):
    case = CASES[cid]
    rows = dict(_variants(_rows(ROOT / "skills" / case["skill"] / target)))[variant]
    r = _run_variant(case, target, rows, tmp_path)
    assert "Traceback" not in r.stderr, r.stderr[-400:]
    if r.returncode == 2:
        assert r.stderr.strip().startswith("error:") and len(r.stderr.strip().splitlines()) == 1


def _mutate_and_run(cid, target, fn, tmp_path):
    case = CASES[cid]
    rows = fn(_rows(ROOT / "skills" / case["skill"] / target))
    return _run_variant(case, target, rows, tmp_path)


def test_missing_column_is_named(tmp_path):
    r = _mutate_and_run("ar_worklist", "examples/invoices.csv", lambda rows: [x[1:] for x in rows], tmp_path)
    assert r.returncode == 2 and "missing columns ['invoice_id']" in r.stderr


@pytest.mark.parametrize("cid,target", [("ar_worklist", "examples/invoices.csv"), ("customer_health", "examples/accounts.csv"),
                                        ("pipeline_q4", "examples/deals.csv"), ("cloud_cost_week", "examples/daily_costs.csv"),
                                        ("commissions_q4", "examples/deals.csv")])
def test_mixed_currencies_are_refused(cid, target, tmp_path):
    def add_currency(rows):
        return [rows[0] + ["currency"]] + [r + (["USD"] if i == 1 else ["INR"]) for i, r in enumerate(rows[1:], 1)]
    r = _mutate_and_run(cid, target, add_currency, tmp_path)
    assert r.returncode == 2 and "several currencies (INR, USD)" in r.stderr


def test_three_way_currency_mismatch_holds_and_totals_split(tmp_path):
    case = CASES["ap_three_way"]
    src = ROOT / "skills" / case["skill"]
    dst = tmp_path / "s"
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
    for name, cur_for in (("pos.csv", lambda r: "INR"), ("invoices.csv", lambda r: "USD" if r[0] == "SL-220" else "INR")):
        rows = _rows(dst / "examples" / name)
        with open(dst / "examples" / name, "w", newline="") as f:
            csv.writer(f).writerows([rows[0] + ["currency"]] + [r + [cur_for(r)] for r in rows[1:]])
    out = json.loads(subprocess.run([sys.executable, *case["args"]], cwd=dst, capture_output=True, text=True).stdout)
    sl = next(i for i in out["invoices"] if i["invoice_id"] == "SL-220")
    assert any(i["code"] == "CURRENCY_MISMATCH" for i in sl["issues"])
    assert out["summary"]["approve_value"] is None and set(out["summary"]["values_by_currency"]) == {"INR", "USD"}
