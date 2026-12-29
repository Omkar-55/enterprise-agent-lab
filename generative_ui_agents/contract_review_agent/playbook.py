"""A buyer-side playbook for software vendor agreements, and an invented contract.

Each clause type has a check that reads a few parameters from the clause and
grades it green (our preferred position), amber (acceptable fallback) or red
(outside the playbook). Every red or amber comes with the redline the
playbook suggests. The parameters are read by rules or by a model; either
way, they must be backed by a quote that appears word for word in the
clause (see extract.py).

Not legal advice: this is a demo of how a playbook review could work.
"""

from __future__ import annotations

from dataclasses import dataclass

CONTRACT_TITLE = "Master Subscription Agreement: Cobalt Analytics Pvt Ltd (vendor) and the customer"

# (clause id, heading, text). Invented for the demo.
CLAUSES = [
    ("fees", "4. Fees and payment",
     "Customer shall pay all undisputed invoices within fifteen (15) days of the invoice date. Late payments "
     "accrue interest at 2% per month."),
    ("term", "5. Term and renewal",
     "This Agreement renews automatically for successive twelve (12) month terms unless either party gives "
     "written notice of non-renewal at least ninety (90) days before the end of the then-current term."),
    ("termination", "6. Termination",
     "Either party may terminate this Agreement for material breach not cured within thirty (30) days of "
     "written notice. Customer may terminate for convenience on sixty (60) days' written notice."),
    ("liability", "9. Limitation of liability",
     "Each party's total liability under this Agreement shall not exceed the fees paid by Customer in the "
     "three (3) months preceding the claim."),
    ("indemnity", "10. Indemnification",
     "Vendor shall defend and indemnify Customer against any third-party claim alleging that the Service "
     "infringes any intellectual property right."),
    ("data", "11. Data protection",
     "Vendor shall notify Customer of a personal data breach without undue delay and in any event within "
     "seven (7) days of becoming aware of it."),
    ("confidentiality", "12. Confidentiality",
     "The obligations in this section survive for two (2) years after termination of this Agreement."),
    ("law", "15. Governing law",
     "This Agreement is governed by the laws of the State of Delaware, and the courts of Delaware have "
     "exclusive jurisdiction."),
    ("assignment", "16. Assignment",
     "Vendor may assign this Agreement to an affiliate or a successor without Customer's consent."),
    ("sla", "Schedule 2. Service levels",
     "Vendor will use commercially reasonable efforts to make the Service available 99.5% of each month. "
     "Service credits are Customer's sole remedy."),
]


# How hard we push: must-haves are worth walking away for; trade-ables can be given up for a must-have.
PRIORITY = {"liability": "Must have", "data": "Must have", "indemnity": "Must have", "law": "Must have",
            "term": "Important", "fees": "Important", "sla": "Important", "termination": "Important",
            "confidentiality": "Trade-able", "assignment": "Trade-able"}


@dataclass
class Finding:
    clause: str
    grade: str  # green | amber | red | unknown
    finding: str
    position: str  # what the playbook wants
    redline: str  # suggested wording, empty for green


WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "ten": 10, "twelve": 12, "fifteen": 15, "thirty": 30, "forty-five": 45, "sixty": 60, "ninety": 90}


def grade(clause: str, p: dict) -> Finding:
    """p holds the parameters read from the clause; None means not stated."""
    def f(g, finding, position, redline=""):
        return Finding(clause, g, finding, position, redline if g != "green" else "")

    if p.get("_review"):  # fail safe: a clause the reader isn't sure about goes to a lawyer, never to green
        return Finding(clause, "unknown", f"Couldn't read this clause with confidence ({p['_review']}). "
                                          "A lawyer should read it.", "See the playbook position for this clause.", "")

    if clause == "fees":
        d = p.get("payment_days")
        pos = "Pay within 45 days; 30 is acceptable."
        if d is None:
            return f("unknown", "Payment period not found.", pos)
        g = "green" if d >= 45 else "amber" if d >= 30 else "red"
        return f(g, f"Pay within {d} days.", pos,
                 "Customer shall pay all undisputed invoices within forty-five (45) days of receipt of a valid invoice.")
    if clause == "term":
        n = p.get("renewal_notice_days")
        pos = "Auto-renewal only with a notice period of 30 days or less; 60 is acceptable."
        if n is None:
            return f("green", "No automatic renewal found.", pos)
        g = "green" if n <= 30 else "amber" if n <= 60 else "red"
        return f(g, f"Renews automatically unless notice is given {n} days before the end of the term.", pos,
                 "Either party may give notice of non-renewal at least thirty (30) days before the end of the "
                 "then-current term. Vendor shall remind Customer in writing sixty (60) days before renewal.")
    if clause == "termination":
        c = p.get("convenience_days")
        pos = "Customer can end for convenience on 90 days' notice or less."
        if c is None:
            return f("red", "Customer has no right to end for convenience.", pos,
                     "Customer may terminate this Agreement for convenience on ninety (90) days' written notice.")
        return f("green" if c <= 90 else "amber", f"Customer can end for convenience on {c} days' notice.", pos,
                 "Customer may terminate this Agreement for convenience on ninety (90) days' written notice.")
    if clause == "liability":
        m = p.get("cap_months")
        pos = "Cap at no less than 12 months of fees; 6 is acceptable. Data breaches and IP claims uncapped."
        if m is None:
            return f("unknown", "Liability cap not found.", pos)
        g = "green" if m >= 12 else "amber" if m >= 6 else "red"
        return f(g, f"Cap is {m} months of fees, with no carve-outs.", pos,
                 "Each party's total liability shall not exceed the fees paid or payable in the twelve (12) months "
                 "preceding the claim, except that this cap does not apply to breach of confidentiality, data "
                 "protection obligations or the indemnities in Section 10.")
    if clause == "indemnity":
        ip = p.get("ip_indemnity")
        pos = "Vendor indemnifies for IP infringement."
        return f("green" if ip else "red", "Vendor gives an IP indemnity." if ip else "No IP indemnity from the vendor.",
                 pos, "Vendor shall defend and indemnify Customer against any third-party claim that the Service "
                      "infringes any intellectual property right.")
    if clause == "data":
        h = p.get("breach_notice_hours")
        pos = "Breach notice within 72 hours; 7 days is outside the playbook."
        if h is None:
            return f("red", "No breach notification deadline.", pos,
                     "Vendor shall notify Customer of a personal data breach within seventy-two (72) hours of "
                     "becoming aware of it.")
        g = "green" if h <= 72 else "amber" if h <= 120 else "red"
        return f(g, f"Breach notice within {h // 24 if h % 24 == 0 else h} {'days' if h % 24 == 0 else 'hours'}.", pos,
                 "Vendor shall notify Customer of a personal data breach within seventy-two (72) hours of "
                 "becoming aware of it.")
    if clause == "confidentiality":
        y = p.get("survival_years")
        pos = "Confidentiality survives at least 5 years; 3 is acceptable."
        if y is None:
            return f("green", "Confidentiality has no end date.", pos)
        g = "green" if y >= 5 else "amber" if y >= 3 else "red"
        return f(g, f"Confidentiality survives {y} years.", pos,
                 "The obligations in this section survive for five (5) years after termination, and for trade "
                 "secrets for as long as they remain trade secrets.")
    if clause == "law":
        law = (p.get("governing_law") or "").lower()
        pos = "Indian law, courts of Bengaluru; Singapore arbitration is acceptable."
        if not law:
            return f("unknown", "Governing law not found.", pos)
        g = "green" if "india" in law or "karnataka" in law else "amber" if "singapore" in law else "red"
        return f(g, f"Governed by the laws of {p['governing_law']}.", pos,
                 "This Agreement is governed by the laws of India, and the courts at Bengaluru have exclusive "
                 "jurisdiction.")
    if clause == "assignment":
        free = p.get("vendor_free_assignment")
        pos = "Neither party assigns without consent, except to a successor of the whole business."
        return f("amber" if free else "green",
                 "Vendor can assign to any affiliate or successor without consent." if free else "Assignment needs consent.",
                 pos, "Neither party may assign this Agreement without the other's prior written consent, not to "
                      "be unreasonably withheld, except to a successor to all or substantially all of its business.")
    if clause == "sla":
        a = p.get("availability_pct")
        sole = p.get("credits_sole_remedy")
        pos = "99.9% availability; credits are not the only remedy for repeated failures."
        if a is None:
            return f("red", "No availability commitment.", pos, "Vendor shall make the Service available 99.9% of each month.")
        g = "green" if a >= 99.9 and not sole else "amber" if a >= 99.5 else "red"
        detail = f"{a}% availability" + (", and service credits are the only remedy." if sole else ".")
        return f(g, detail.capitalize() if detail[0].isalpha() else detail, pos,
                 "Vendor shall make the Service available 99.9% of each month. If availability falls below 99.5% in "
                 "any two months of a rolling six, Customer may terminate without penalty.")
    return f("unknown", "No playbook rule for this clause.", "")
