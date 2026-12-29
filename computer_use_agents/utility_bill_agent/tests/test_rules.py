from pathlib import Path

from utility_bill_agent.rules import check, load_accounts, parse_bill

HERE = Path(__file__).parents[1]
ACCTS = {a["account"]: a for a in load_accounts(HERE / "accounts.csv")}
BILLS = HERE / "apps" / "bills"


def test_bill_fields_are_read_from_the_pdf():
    b = parse_bill(BILLS / "SFI-2612-77134.pdf")
    assert (b.account, b.bill_no, b.month) == ("SF-77134", "SFI-2612-77134", "December 2026")
    assert (b.current, b.arrears, b.late_fee, b.amount_due) == (4720.0, 4720.0, 600.0, 10040.0)


def test_each_reason_a_bill_goes_to_a_person():
    got = {f.stem: check(ACCTS[parse_bill(f).account], parse_bill(f)).result for f in BILLS.glob("VLB-2612-*.pdf")}
    assert got == {"VLB-2612-0023": "ready", "VLB-2612-0057": "spike", "VLB-2612-0311": "estimated_read"}
    assert check(ACCTS["SF-77134"], parse_bill(BILLS / "SFI-2612-77134.pdf")).result == "arrears"


def test_last_months_bill_is_not_this_months():
    c = check(ACCTS["VL-4410023"], parse_bill(BILLS / "VLB-2611-0023.pdf"))
    assert c.result == "wrong_bill" and "November 2026" in c.detail


def test_no_bill():
    assert check(ACCTS["VL-4410498"], None, not_issued=True).result == "not_issued"
    assert check(ACCTS["VL-4410498"], None).result == "not_downloaded"
