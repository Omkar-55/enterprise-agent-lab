"""Field library for first notice of loss (FNOL) claim intake.

The agent never invents form fields. It picks from this governed library, so
compliance and ops can review every question a customer may be asked. The LLM
decides *which* fields are still needed and pre-fills what it understood; the
compiler turns that plan into A2UI.
"""

from __future__ import annotations

from dataclasses import dataclass, field

CLAIM_TYPES = {
    "motor": "Motor (car or two-wheeler)",
    "health": "Health (hospitalisation)",
    "home": "Home (property damage or theft)",
    "travel": "Travel (baggage, delay, medical abroad)",
}

YES_NO = [("yes", "Yes"), ("no", "No")]


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    kind: str  # text | longText | number | date | choice | phone
    required: bool = True
    options: tuple[tuple[str, str], ...] = ()
    placeholder: str | None = None
    pattern: str | None = None
    pattern_message: str | None = None
    # Shown only when another answer matches, e.g. ("injuries", "yes").
    when: tuple[str, str] | None = None
    help: str = ""


COMMON = [
    Field("policy_number", "Policy number", "text", placeholder="e.g. MTR-2291-4410",
          pattern=r"^[A-Z]{2,4}-?[0-9]{3,6}-?[0-9]{0,6}$",
          pattern_message="Use the format on your policy, e.g. MTR-2291-4410."),
    Field("incident_date", "Date of incident", "date"),
    Field("incident_location", "Where did it happen?", "text", placeholder="Area, city"),
    Field("description", "What happened?", "longText"),
    Field("contact_phone", "Mobile number for updates", "phone", placeholder="10-digit mobile",
          pattern=r"^[6-9][0-9]{9}$", pattern_message="Enter a 10-digit Indian mobile number."),
]

BY_TYPE: dict[str, list[Field]] = {
    "motor": [
        Field("vehicle_registration", "Vehicle registration", "text", placeholder="KA01AB1234",
              pattern=r"^[A-Z]{2}[0-9]{1,2}[A-Z]{0,3}[0-9]{4}$",
              pattern_message="Registration like KA01AB1234 (no spaces)."),
        Field("third_party_involved", "Was another vehicle or person involved?", "choice", options=tuple(YES_NO)),
        Field("injuries", "Was anyone injured?", "choice", options=tuple(YES_NO)),
        Field("injury_details", "Who was injured and where are they being treated?", "longText",
              when=("injuries", "yes")),
        Field("police_report_number", "FIR / police report number", "text", required=False,
              help="Required for third-party or injury claims."),
        Field("vehicle_drivable", "Can the vehicle be driven?", "choice", options=tuple(YES_NO)),
        Field("estimated_cost", "Estimated repair cost (₹)", "number"),
    ],
    "health": [
        Field("patient_name", "Patient name", "text"),
        Field("hospital_name", "Hospital", "text"),
        Field("admission_date", "Admission date", "date"),
        Field("claim_mode", "How do you want to claim?", "choice",
              options=(("cashless", "Cashless at network hospital"), ("reimbursement", "Reimbursement"))),
        Field("diagnosis", "Diagnosis or treatment (as written by the doctor)", "longText"),
        Field("estimated_cost", "Estimated bill amount (₹)", "number"),
    ],
    "home": [
        Field("peril", "What caused the loss?", "choice",
              options=(("fire", "Fire"), ("theft", "Theft / burglary"), ("water", "Water / flood"),
                       ("other", "Something else"))),
        Field("police_report_number", "FIR / police report number", "text", when=("peril", "theft")),
        Field("items_damaged", "Items damaged or stolen", "longText"),
        Field("estimated_cost", "Estimated loss (₹)", "number"),
    ],
    "travel": [
        Field("trip_destination", "Destination", "text"),
        Field("issue_type", "What went wrong?", "choice",
              options=(("baggage", "Lost or delayed baggage"), ("delay", "Flight delay or cancellation"),
                       ("medical", "Medical treatment abroad"))),
        Field("carrier_reference", "Airline PIR / booking reference", "text", required=False),
        Field("estimated_cost", "Amount claimed (₹)", "number"),
    ],
}


def fields_for(claim_type: str, answers: dict[str, str] | None = None) -> list[Field]:
    """Fields to show for a claim type, honouring conditional `when` rules."""
    answers = answers or {}
    out: list[Field] = []
    for f in COMMON + BY_TYPE.get(claim_type, []):
        if f.when and answers.get(f.when[0]) != f.when[1]:
            continue
        out.append(f)
    return out


def all_keys() -> list[str]:
    keys: list[str] = []
    for f in COMMON + [f for fs in BY_TYPE.values() for f in fs]:
        if f.key not in keys:
            keys.append(f.key)
    return keys


def field_catalog_text() -> str:
    """Field library as prompt context for the LLM planner."""
    lines = ["Common fields: " + ", ".join(f"{f.key} ({f.label})" for f in COMMON)]
    for t, fs in BY_TYPE.items():
        lines.append(f"{t} fields: " + ", ".join(
            f"{f.key} ({f.label}{'; options ' + '/'.join(v for v, _ in f.options) if f.options else ''})" for f in fs))
    return "\n".join(lines)
