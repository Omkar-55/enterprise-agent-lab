"""Generate the four sample vendor invoices (PDF). Fictional vendors, three different layouts.

    python invoice_entry_agent/sample_invoices/make_samples.py

1. Brightline Packaging   clean, layout A
2. Coastal Cold Chain     clean, layout B (different labels and date style)
3. Brightline Packaging   re-sent invoice that is already posted (the portal should reject it)
4. Meridian Office        arithmetic error on the invoice (should never reach the portal)
"""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

HERE = Path(__file__).parent
BUYER = ["Bill to: Halcyon Retail Pvt Ltd", "No. 14, Outer Ring Road, Bengaluru 560103", "GSTIN 29AAHCH5521P1Z7"]


def _money(x: float) -> str:
    return f"{x:,.2f}"


def layout_a(path: Path, *, vendor, vendor_lines, tax_id, inv_no, date_text, po, items, gst_rate, total_override=None):
    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    y = h - 60
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, y, vendor)
    c.setFont("Helvetica", 9)
    for line in vendor_lines + [f"GSTIN: {tax_id}"]:
        y -= 13
        c.drawString(50, y, line)
    c.setFont("Helvetica-Bold", 13)
    c.drawString(400, h - 60, "TAX INVOICE")
    c.setFont("Helvetica", 10)
    c.drawString(400, h - 80, f"Invoice No: {inv_no}")
    c.drawString(400, h - 94, f"Invoice Date: {date_text}")
    c.drawString(400, h - 108, f"PO Number: {po}")
    c.drawString(400, h - 122, "Currency: INR")
    y -= 30
    for line in BUYER:
        c.drawString(50, y, line)
        y -= 13
    y -= 20
    c.setFont("Helvetica-Bold", 10)
    for x, t in ((50, "No"), (80, "Description"), (360, "Qty"), (410, "Rate"), (490, "Amount")):
        c.drawString(x, y, t)
    c.setFont("Helvetica", 10)
    subtotal = 0.0
    for i, (desc, qty, rate) in enumerate(items, 1):
        y -= 16
        amt = round(qty * rate, 2)
        subtotal += amt
        c.drawString(50, y, str(i))
        c.drawString(80, y, desc)
        c.drawString(360, y, f"{qty:g}")
        c.drawString(410, y, _money(rate))
        c.drawString(490, y, _money(amt))
    tax = round(subtotal * gst_rate, 2)
    total = total_override if total_override is not None else round(subtotal + tax, 2)
    y -= 30
    c.drawString(380, y, "Subtotal:")
    c.drawString(490, y, _money(subtotal))
    y -= 14
    c.drawString(380, y, f"IGST @ {gst_rate * 100:g}%:")
    c.drawString(490, y, _money(tax))
    y -= 14
    c.setFont("Helvetica-Bold", 10)
    c.drawString(380, y, "Total Amount Due:")
    c.drawString(490, y, _money(total))
    c.setFont("Helvetica", 8)
    c.drawString(50, 60, "Payment within terms to the bank account on file. This is a computer generated invoice.")
    c.save()


def layout_b(path: Path):
    """A logistics provider's bill: different labels, date style and column order."""
    items = [("Reefer truck Bengaluru-Chennai FTL", 2, 38500.00), ("Cold storage pallet-days", 64, 210.00)]
    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 18)
    c.drawString(50, h - 60, "COASTAL COLD CHAIN LOGISTICS")
    c.setFont("Helvetica", 9)
    c.drawString(50, h - 75, "Plot 7, MIDC Taloja, Navi Mumbai 410208  |  GST Reg. No. 27AACCC9876L1Z2")
    c.setFont("Helvetica", 10)
    c.drawString(50, h - 110, "Bill No.: CCL/26-27/0932")
    c.drawString(50, h - 124, "Dated: 21-Dec-2026")
    c.drawString(50, h - 138, "Customer PO: PO-HR-77830")
    c.drawString(300, h - 110, "Customer: Halcyon Retail Pvt Ltd")
    c.drawString(300, h - 124, "Place of supply: Karnataka")
    y = h - 180
    c.setFont("Helvetica-Bold", 10)
    for x, t in ((50, "Sr"), (80, "Service"), (360, "Units"), (410, "Rate"), (490, "Value")):
        c.drawString(x, y, t)
    c.setFont("Helvetica", 10)
    subtotal = 0.0
    for i, (desc, qty, rate) in enumerate(items, 1):
        y -= 16
        amt = qty * rate
        subtotal += amt
        c.drawString(50, y, str(i))
        c.drawString(80, y, desc)
        c.drawString(360, y, f"{qty:g}")
        c.drawString(410, y, _money(rate))
        c.drawString(490, y, _money(amt))
    tax = round(subtotal * 0.18, 2)
    y -= 30
    c.drawString(380, y, "Taxable value:")
    c.drawString(490, y, _money(subtotal))
    y -= 14
    c.drawString(380, y, "GST 18%:")
    c.drawString(490, y, _money(tax))
    y -= 14
    c.setFont("Helvetica-Bold", 10)
    c.drawString(380, y, "Grand Total (INR):")
    c.drawString(490, y, _money(subtotal + tax))
    c.save()


def main() -> None:
    layout_a(
        HERE / "01_brightline_INV-BP-4471.pdf",
        vendor="Brightline Packaging Pvt Ltd",
        vendor_lines=["Survey 88, Peenya Industrial Area", "Bengaluru 560058"],
        tax_id="29ABCPB1234K1Z5",
        inv_no="INV-BP-4471",
        date_text="18 Dec 2026",
        po="PO-HR-77812",
        items=[("Corrugated shipper box 12x10x8 (pack of 50)", 40, 1250.00), ("Printed tamper tape 48mm", 120, 85.00), ("Pallet wrap film 500m", 30, 640.00)],
        gst_rate=0.18,
    )
    layout_b(HERE / "02_coastal_CCL-0932.pdf")
    layout_a(
        HERE / "03_brightline_INV-BP-4380_resent.pdf",
        vendor="Brightline Packaging Pvt Ltd",
        vendor_lines=["Survey 88, Peenya Industrial Area", "Bengaluru 560058"],
        tax_id="29ABCPB1234K1Z5",
        inv_no="INV-BP-4380",
        date_text="02 Dec 2026",
        po="PO-HR-77655",
        items=[("Corrugated shipper box 12x10x8 (pack of 50)", 28, 1250.00)],
        gst_rate=0.18,
    )
    layout_a(
        HERE / "04_meridian_MOS-11902.pdf",
        vendor="Meridian Office Supplies",
        vendor_lines=["22 Nehru Place", "New Delhi 110019"],
        tax_id="07AAGFM4455Q1Z9",
        inv_no="MOS-11902",
        date_text="19 Dec 2026",
        po="PO-HR-77840",
        items=[("A4 copier paper 75gsm (ream)", 150, 245.00), ("Whiteboard markers (box of 10)", 30, 190.00), ("Archive box files", 60, 90.00)],
        gst_rate=0.18,
        total_override=56436.00,  # transposed digits: should be 56,463.00
    )
    print("wrote", sorted(p.name for p in HERE.glob("*.pdf")))


if __name__ == "__main__":
    main()
