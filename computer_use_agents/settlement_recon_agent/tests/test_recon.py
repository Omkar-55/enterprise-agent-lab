from datetime import date

from settlement_recon_agent.agent import Collected
from settlement_recon_agent.apps.data import BANK_LINES, SETTLEMENTS
from settlement_recon_agent.recon import BankLine, Settlement, reconcile


def _data():
    s = [Settlement(**{**x, "date": x["date"].strftime("%d/%m/%Y"), "net": f"{x['net']:,.2f}"}) for x in SETTLEMENTS]
    b = [BankLine(**{**x, "date": x["date"].strftime("%d %b %Y")}) for x in BANK_LINES if x["date"] >= date(2026, 12, 16)]
    return s, b


def test_planted_breaks_are_found():
    s, b = _data()
    r = reconcile(s, b, date(2026, 12, 15), date(2026, 12, 21))
    kinds = {i.settlement_id or i.utr: i.kind for i in r.items}
    assert kinds["S-1007"] == "missing_credit"
    assert kinds["S-1011"] == "amount_mismatch"
    assert kinds["S-1003"] == "timing_difference"
    assert kinds["SBIN426353981744"] == "unexplained_credit"
    assert kinds["S-1014"] == "adjacent_period"  # outside the period, credited: not a break
    assert len(r.of("matched")) == 10 and len(r.breaks) == 3
    t = r.totals()
    assert round(t["expected_net"] - t["credited"], 2) == 48658.77


def test_matches_by_amount_when_reference_is_missing():
    s = [Settlement(id="S-1", date="15/12/2026", gross="100.00", fees="2.36", net="97.64", utr="PFLW1")]
    b = [BankLine(date="16 Dec 2026", desc="NEFT CR PAYFLOW SETTLEMENT", utr="BANKREF9", credit="97.64")]
    r = reconcile(s, b, date(2026, 12, 15), date(2026, 12, 15))
    assert [i.kind for i in r.items] == ["matched"]


def test_completeness_check_catches_a_skipped_page():
    c = Collected()
    c.add_settlements([{"id": "S-1", "date": "15/12/2026", "gross": "1", "fees": "0", "net": "1", "utr": "U1"}])
    c.portal_totals = {"gateway": 13, "bank": 0}
    assert "gateway: collected 1 unique rows, the portal shows 13" in c.completeness()


def test_bad_rows_are_rejected_not_guessed():
    c = Collected()
    assert c.add_bank([{"date": "31/02/2026", "desc": "x", "utr": "u", "credit": "1"}]) == 0
    assert c.rejected
