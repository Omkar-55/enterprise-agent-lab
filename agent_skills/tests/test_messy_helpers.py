"""The shared readers, tested once here, and every skill's copy checked against this one."""
import filecmp
import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "shared" / "_messy.py"
spec = importlib.util.spec_from_file_location("_messy_shared", SHARED)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def test_every_skill_copy_matches_the_shared_file():
    copies = sorted(ROOT.glob("skills/*/scripts/_messy.py"))
    assert copies, "no skill uses the shared readers yet"
    drift = [str(c.relative_to(ROOT)) for c in copies if not filecmp.cmp(c, SHARED, shallow=False)]
    assert not drift, f"copies differ from shared/_messy.py: {drift}; copy it again with python3 harness/sync_messy.py"


def test_amounts():
    for s, v in [("₹ 1,20,000.50", 120000.5), ("Rs. 450", 450), ("$390.29", 390.29), ("(1,200)", -1200),
                 ("-1200", -1200), ("1200 INR", 1200), (" 6,000 ", 6000), (".5", 0.5), (42, 42)]:
        assert m.amount(s) == v, s
    assert m.amount("") is None and m.amount(None) is None
    for bad in ("n/a", "-", "12 lakh", "1.2.3", "abc"):
        with pytest.raises(ValueError, match="cost"):
            m.amount(bad, "cost")
    assert m.percent("2.1%") == 2.1 and m.integer("50,112") == 50112
    with pytest.raises(ValueError):
        m.integer("50,112.5")


def test_dates_and_times():
    want = date(2026, 12, 24)
    for s in ("2026-12-24", "2026-12-24T10:00:00+05:30", "24/12/2026", "24-12-2026", "24.12.2026", "24-Dec-2026",
              "24 Dec 2026", "24 December 2026", "Dec 24, 2026"):
        assert m.parse_date(s) == want, s
    assert m.parse_date("04/01/2027") == date(2027, 1, 4)  # day first
    assert m.parse_date("") is None
    with pytest.raises(ValueError, match="due"):
        m.parse_date("12/24/2026", "due")  # month first is not guessed
    for s, v in [("06:00", (6, 0)), ("6:00 AM", (6, 0)), ("2 PM", (14, 0)), ("12:00 AM", (0, 0)), ("12 pm", (12, 0)),
                 ("14:00:00", (14, 0)), ("1400", (14, 0))]:
        assert m.parse_time(s) == v, s
    for bad in ("13 PM", "25:00", "noon"):
        with pytest.raises(ValueError):
            m.parse_time(bad)


def test_names_labels_and_yes_no(tmp_path):
    assert m.key("Sara  Lim.") == m.key("sara lim") and m.code(" sku-oil-1l ") == "SKU-OIL-1L"
    assert m.snake("Qty Ordered") == "qty_ordered" and m.snake("In Transit") == "in_transit"
    assert m.match("Customer-Facing", ["customer-facing", "bug"]) == "customer-facing"
    assert m.match("Photo", ["photograph"], {"photo": "photograph"}) == "photograph"
    assert m.match("something else", ["bug"]) is None
    assert m.split_list("pricing, reporting") == m.split_list("pricing;reporting") == ["pricing", "reporting"]
    assert [m.yes_no(x) for x in ("Yes", "Y", "TRUE", "Approved", "No", "pending", True, "maybe")] == \
        [True, True, True, True, False, False, True, None]
    p = tmp_path / "x.csv"
    p.write_bytes("\ufeffPO Id, Qty Ordered\r\n# note\r\nPO-1, 4000\r\n,\r\nPO Id,Qty Ordered\r\n\r\nPO-2,5\r\n".encode())
    rows, skipped = m.read_rows(p)
    assert rows == [{"po_id": "PO-1", "qty_ordered": "4000"}, {"po_id": "PO-2", "qty_ordered": "5"}] and skipped == 1
    assert m.strip_fences("```sql\nSELECT 1;\n```") == "SELECT 1;"
    assert m.strip_fences("SELECT 1;") == "SELECT 1;"
