from pathlib import Path

from invoice_entry_agent.extract import extract_offline, portal_date, validate

SAMPLES = Path(__file__).parents[1] / "sample_invoices"


def _check(name):
    return validate(extract_offline(SAMPLES / name))


def test_clean_invoice_layout_a():
    c = _check("01_brightline_INV-BP-4471.pdf")
    assert c.ok and c.vendor_id == "V1001"
    inv = c.invoice
    assert (inv.invoice_number, inv.invoice_date, inv.po_number) == ("INV-BP-4471", "2026-12-18", "PO-HR-77812")
    assert len(inv.lines) == 3 and inv.total == 93692.00 and inv.tax_amount == 14292.00
    assert inv.vendor_tax_id == "29ABCPB1234K1Z5"  # the seller's, not the buyer's GSTIN


def test_clean_invoice_layout_b_different_labels():
    c = _check("02_coastal_CCL-0932.pdf")
    assert c.ok and c.vendor_id == "V1002"
    assert c.invoice.invoice_number == "CCL/26-27/0932"
    assert c.invoice.invoice_date == "2026-12-21"
    assert c.invoice.total == 106719.20


def test_arithmetic_error_goes_to_exception_queue():
    c = _check("04_meridian_MOS-11902.pdf")
    assert not c.ok
    assert "56,463.00" in c.issues[0] and "56,436.00" in c.issues[0]


def test_portal_date_format():
    assert portal_date("2026-12-02") == "02/12/2026"


def test_pdf_text_is_one_run_per_line_on_any_pypdf():
    """pypdf 7 joins runs on a baseline in extract_text(); our reader must not depend on that layout."""
    from invoice_entry_agent.extract import pdf_text

    lines = pdf_text(SAMPLES / "01_brightline_INV-BP-4471.pdf").splitlines()
    assert "Currency: INR" in lines and "Bill to: Halcyon Retail Pvt Ltd" in lines
    assert "1,250.00" in lines and "Total Amount Due:" in lines
