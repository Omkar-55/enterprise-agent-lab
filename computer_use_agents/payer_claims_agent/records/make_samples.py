"""Generate the sample treatment notes (PDF). Fictional clinic and patients.

    python payer_claims_agent/records/make_samples.py
"""

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

HERE = Path(__file__).parent
NOTES = {
    "LPC-24054_treatment_notes.pdf": ["Patient: D. Rao   Member ID: MHP-918877", "Date of service: 08/12/2026   CPT 97110",
                                      "Therapeutic exercise, 45 minutes, lumbar stabilisation.", "Therapist: Lakeshore Physio Clinic, reg. LPC-T-0192"],
    "LPC-24052_treatment_notes.pdf": ["Patient: S. Iyer   Member ID: MHP-771920", "Date of service: 03/12/2026   CPT 97140",
                                      "Manual therapy, 30 minutes, cervical spine.", "Therapist: Lakeshore Physio Clinic, reg. LPC-T-0192"],
}


def main() -> None:
    for name, lines in NOTES.items():
        c = canvas.Canvas(str(HERE / name), pagesize=A4)
        c.setFont("Helvetica-Bold", 15)
        c.drawString(60, 780, "Lakeshore Physio Clinic - Treatment notes")
        c.setFont("Helvetica", 11)
        for i, line in enumerate(lines):
            c.drawString(60, 740 - 20 * i, line)
        c.save()
    print("wrote", ", ".join(NOTES))


if __name__ == "__main__":
    main()
