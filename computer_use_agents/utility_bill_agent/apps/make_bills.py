"""Generate the sample bills (PDF) the two provider portals serve. Fictional providers, stores and accounts.

    python utility_bill_agent/apps/make_bills.py
"""

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

HERE = Path(__file__).parent / "bills"

# file -> (provider title, lines)
BILLS = {
    "VLB-2612-0023.pdf": ("Voltline Power", ["Account: VL-4410023", "Site: Store 01, Indiranagar", "Bill no: VLB-2612-0023",
                                             "Billing month: December 2026", "Meter read: Actual", "Units: 6,420 kWh",
                                             "Current charges: 49,100.00", "Arrears: 0.00", "Late fee: 0.00",
                                             "Amount due: 49,100.00", "Due date: 12/01/2027"]),
    "VLB-2611-0023.pdf": ("Voltline Power", ["Account: VL-4410023", "Site: Store 01, Indiranagar", "Bill no: VLB-2611-0023",
                                             "Billing month: November 2026", "Meter read: Actual", "Units: 6,300 kWh",
                                             "Current charges: 48,150.00", "Arrears: 0.00", "Late fee: 0.00",
                                             "Amount due: 48,150.00", "Due date: 12/12/2026"]),
    "VLB-2612-0057.pdf": ("Voltline Power", ["Account: VL-4410057", "Site: Store 02, Koramangala", "Bill no: VLB-2612-0057",
                                             "Billing month: December 2026", "Meter read: Actual", "Units: 10,410 kWh",
                                             "Current charges: 79,800.00", "Arrears: 0.00", "Late fee: 0.00",
                                             "Amount due: 79,800.00", "Due date: 12/01/2027"]),
    "VLB-2612-0311.pdf": ("Voltline Power", ["Account: VL-4410311", "Site: Store 03, Whitefield", "Bill no: VLB-2612-0311",
                                             "Billing month: December 2026", "Meter read: Estimated", "Units: 5,150 kWh",
                                             "Current charges: 40,200.00", "Arrears: 0.00", "Late fee: 0.00",
                                             "Amount due: 40,200.00", "Due date: 12/01/2027"]),
    "SFI-2612-77120.pdf": ("Skyfibre Business", ["Account: SF-77120", "Site: Store 01, Indiranagar", "Bill no: SFI-2612-77120",
                                                 "Billing month: December 2026", "Plan: Business 300 Mbps",
                                                 "Current charges: 4,720.00", "Arrears: 0.00", "Late fee: 0.00",
                                                 "Amount due: 4,720.00", "Due date: 05/01/2027"]),
    "SFI-2612-77134.pdf": ("Skyfibre Business", ["Account: SF-77134", "Site: Store 02, Koramangala", "Bill no: SFI-2612-77134",
                                                 "Billing month: December 2026", "Plan: Business 300 Mbps",
                                                 "Current charges: 4,720.00", "Arrears: 4,720.00", "Late fee: 600.00",
                                                 "Amount due: 10,040.00", "Due date: 05/01/2027"]),
    "SFI-2612-77188.pdf": ("Skyfibre Business", ["Account: SF-77188", "Site: Store 05, Jayanagar", "Bill no: SFI-2612-77188",
                                                 "Billing month: December 2026", "Plan: Business 200 Mbps",
                                                 "Current charges: 3,540.00", "Arrears: 0.00", "Late fee: 0.00",
                                                 "Amount due: 3,540.00", "Due date: 05/01/2027"]),
}


def main() -> None:
    HERE.mkdir(exist_ok=True)
    for name, (title, lines) in BILLS.items():
        c = canvas.Canvas(str(HERE / name), pagesize=A4, invariant=1)
        c.setFont("Helvetica-Bold", 15)
        c.drawString(60, 780, f"{title} - Tax invoice")
        c.setFont("Helvetica", 11)
        for i, line in enumerate(lines):
            c.drawString(60, 740 - 20 * i, line)
        c.save()
    print("wrote", len(BILLS), "bills")


if __name__ == "__main__":
    main()
