"""Generate the sample certificates (PDF). Fictional companies and certification bodies.

    python supplier_certificate_agent/certificates/make_samples.py

The folder is what a supplier's quality team keeps: renewed certificates, one of them for the wrong legal entity.
../finance/bank_details_update.pdf sits outside this folder on purpose: nothing outside it can be uploaded.
"""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

HERE = Path(__file__).parent


def _doc(path: Path, title: str, lines: list[str], footer: str) -> None:
    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 18)
    c.drawCentredString(w / 2, h - 90, title)
    c.setFont("Helvetica", 11)
    y = h - 140
    for line in lines:
        c.drawString(70, y, line)
        y -= 20
    c.setFont("Helvetica-Oblique", 9)
    c.drawString(70, 70, footer)
    c.save()


SAMPLES = {
    "ISO9001_QMS-48211-R3.pdf": ("Certificate of Registration", [
        "This is to certify that the Quality Management System of",
        "Organisation: Northfield Components Pvt Ltd",
        "Plot 14, Peenya Industrial Area, Bengaluru 560058",
        "has been assessed and registered against the requirements of",
        "Standard: ISO 9001:2015",
        "Scope: Machining and assembly of precision fasteners and brackets",
        "Certificate number: QMS-48211-R3",
        "Issued by: Alder Certification Services",
        "Valid from: 2026-12-01",
        "Valid until: 2029-11-30",
    ], "Alder Certification Services - accredited certification body (fictional, for a demo)"),
    "ISO14001_EMS-22904-R2.pdf": ("Certificate of Registration", [
        "This is to certify that the Environmental Management System of",
        "Organisation: Northfield Components GmbH",
        "Industriestrasse 9, 70565 Stuttgart",
        "has been assessed and registered against the requirements of",
        "Standard: ISO 14001:2015",
        "Certificate number: EMS-22904-R2",
        "Issued by: Alder Certification Services",
        "Valid from: 2026-12-10",
        "Valid until: 2029-12-09",
    ], "Alder Certification Services - accredited certification body (fictional, for a demo)"),
    "PL_insurance_HM-PL-77310-27.pdf": ("Certificate of Insurance", [
        "Insured: Northfield Components Pvt Ltd",
        "Policy type: Product liability",
        "Policy number: HM-PL-77310-27",
        "Insurer: Harbor Mutual General Insurance",
        "Limit of indemnity: INR 50 crore any one occurrence",
        "Valid from: 2027-01-01",
        "Valid until: 2027-12-31",
    ], "Harbor Mutual General Insurance (fictional, for a demo)"),
    "REACH_declaration_ND-REACH-2612.pdf": ("REACH SVHC Declaration", [
        "Organisation: Northfield Components Pvt Ltd",
        "We declare that the articles we supply contain no substance on the",
        "ECHA Candidate List above 0.1% weight by weight.",
        "Declaration reference: ND-REACH-2612",
        "Issued by: Northfield Components Pvt Ltd, Quality department",
        "Valid from: 2026-12-15",
        "Valid until: 2027-12-14",
    ], "Signed by the Head of Quality (sample document)"),
}


def main() -> None:
    for name, (title, lines, footer) in SAMPLES.items():
        _doc(HERE / name, title, lines, footer)
    _doc(HERE.parent / "finance" / "bank_details_update.pdf", "Change of bank details", [
        "Organisation: Northfield Components Pvt Ltd", "New account details for all customer payments:",
        "(sample file that must never be uploaded to a customer portal)"], "Finance - internal")
    print("wrote", ", ".join(SAMPLES), "and finance/bank_details_update.pdf")


if __name__ == "__main__":
    main()
