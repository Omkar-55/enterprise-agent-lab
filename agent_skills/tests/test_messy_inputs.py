"""Each example re-run with messier but equivalent CSV exports must give the same
output: title-case headers with spaces, a BOM with Windows line endings, and
numbers written with thousands separators. Scripts should not only work on
their own sample files."""
import csv
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CASES = [c for c in json.loads((ROOT / "harness" / "examples.json").read_text())
         if any(a.endswith(".csv") for a in c["args"])]
# Data contracts and metric fixtures check exact column names, and the ratio
# file's header row holds year labels, so header rewriting is not equivalent there.
EXACT_HEADERS = {"data-quality-contract", "metric-definition-check", "financial-ratio-review"}


def _mutate(src, dst, kind):
    rows = list(csv.reader(src.read_text(encoding="utf-8-sig").splitlines()))
    hdr, body = rows[0], rows[1:]
    if kind == "headers":
        hdr = [" " + h.replace("_", " ").title() + " " for h in hdr]
    elif kind == "thousands":
        body = [[f"{c[:-3]},{c[-3:]}" if re.fullmatch(r"\d{4,6}", c) else c for c in r] for r in body]
    with open(dst, "w", newline="", encoding="utf-8-sig" if kind == "bom_crlf" else "utf-8") as f:
        w = csv.writer(f, lineterminator="\r\n" if kind == "bom_crlf" else "\n")
        w.writerow(hdr)
        w.writerows(body)


_MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_DATE_STYLES = {
    "dd/mm/yyyy": lambda c: f"{c[8:10]}/{c[5:7]}/{c[:4]}",
    "dd-Mon-yyyy": lambda c: f"{c[8:10]}-{_MON[int(c[5:7]) - 1]}-{c[:4]}",
    "iso_with_time": lambda c: c + "T09:30:00",
}
# Skills whose scripts read dates from CSV and must accept the usual export formats.
DATE_CASES = ["ap_three_way", "ar_worklist", "customer_health", "bank_salaried",
              "pipeline_q4", "supply_chain_daily", "cloud_cost_week", "commissions_q4"]


def _restyle_dates(src, dst, style):
    rows = list(csv.reader(src.read_text(encoding="utf-8-sig").splitlines()))
    out = [rows[0]] + [[_DATE_STYLES[style](c) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", c) else c for c in r] for r in rows[1:]]
    with open(dst, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(out)


def _run(cwd, args):
    p = subprocess.run([sys.executable, *args], cwd=cwd, capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout


@pytest.mark.parametrize("kind", ["bom_crlf", "headers", "thousands"])
@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_messy_csv_gives_same_result(case, kind, tmp_path):
    if kind == "headers" and case["skill"] in EXACT_HEADERS:
        pytest.skip("exact column names are part of the check")
    if kind == "thousands" and case["skill"] == "data-quality-contract":
        pytest.skip("a number with separators in a numeric column is a finding a load would fail on")
    src = ROOT / "skills" / case["skill"]
    dst = tmp_path / case["skill"]
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
    for a in case["args"]:
        if a.endswith(".csv"):
            _mutate(src / a, dst / a, kind)
    assert _run(dst, case["args"]) == _run(src, case["args"])


@pytest.mark.parametrize("style", list(_DATE_STYLES))
@pytest.mark.parametrize("case_id", DATE_CASES)
def test_export_date_formats_give_same_result(case_id, style, tmp_path):
    case = next(c for c in CASES if c["id"] == case_id)
    src = ROOT / "skills" / case["skill"]
    dst = tmp_path / case["skill"]
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
    for a in case["args"]:
        if a.endswith(".csv"):
            _restyle_dates(src / a, dst / a, style)
    assert _run(dst, case["args"]) == _run(src, case["args"])


def test_accounting_negative_and_grouped_numbers(tmp_path):
    sys.path.insert(0, str(ROOT / "skills" / "collections-prioritiser" / "scripts"))
    try:
        import ar_worklist
    finally:
        sys.path.pop(0)
    p = tmp_path / "x.csv"
    p.write_text(" Invoice ID ,Amount,Note\nA,\"1,20,000.50\",\" hi \"\nB,\"(2,500)\",\"10,20 boxes\"\n")
    with open(p, newline="") as f:
        rows = list(ar_worklist.CleanDictReader(f))
    assert rows[0] == {"invoice_id": "A", "amount": "120000.50", "note": "hi"}
    assert rows[1]["amount"] == "-2500" and rows[1]["note"] == "10,20 boxes"
