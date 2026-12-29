"""Decide the next step for each claim on the clinic's worklist from what the payer portal shows. Plain code.

The reason codes are the claim adjustment reason codes payers send (CO-16 missing information, CO-29 filing limit,
CO-45 fee schedule, CO-197 no prior authorisation) and remark N706 (documentation requested).
"""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from pathlib import Path

HERE = Path(__file__).parent


@dataclass
class Status:
    """What the payer portal shows for one claim, as the agent read it."""

    claim: str            # the clinic's claim id
    found: bool
    claim_no: str = ""
    status: str = ""
    paid: str = ""
    code: str = ""
    remark: str = ""
    url: str = ""


@dataclass
class Step:
    claim: str
    payer: str
    patient: str
    decision: str         # closed | underpaid | appeal | resubmit | correct_and_resubmit | send_records | write_off_review | wait | chase_records
    detail: str
    claim_no: str = ""
    record: str = ""      # file to send, for send_records
    outcome: str = ""


def load_worklist(path: Path = HERE / "worklist.csv") -> list[dict]:
    with path.open() as f:
        return list(csv.DictReader(f))


def _rupees(text: str) -> int:
    digits = "".join(ch for ch in str(text) if ch.isdigit())
    return int(digits) if digits else 0


def decide(worklist: list[dict], statuses: dict[str, Status], records: Path) -> list[Step]:
    steps = []
    for w in worklist:
        s = statuses.get(w["claim"])
        st = Step(w["claim"], w["payer"], w["patient"], "wait", "", claim_no=s.claim_no if s else "")
        if s is None:
            st.decision, st.detail = "wait", "not read from the portal; check by hand"
        elif not s.found:
            st.decision, st.detail = "resubmit", "the payer has no record of this claim: resubmit it"
        elif s.status == "Paid":
            paid, expected = _rupees(s.paid), int(w["expected"])
            if paid >= expected:
                st.decision, st.detail = "closed", f"paid ₹{paid:,} as expected"
            else:
                st.decision = "underpaid"
                st.detail = f"paid ₹{paid:,} of the expected ₹{expected:,} ({s.code or 'no code'}): dispute against the contract rate"
        elif s.status == "Denied" and s.code == "CO-197":
            if w["prior_auth"]:
                st.decision, st.detail = "appeal", f"denied for no prior authorisation, but we hold {w['prior_auth']}: appeal with it"
            else:
                st.decision, st.detail = "write_off_review", "denied for no prior authorisation and we hold none"
        elif s.status == "Denied" and s.code == "CO-16":
            st.decision, st.detail = "correct_and_resubmit", f"denied: {s.remark}. Correct the claim and resubmit"
        elif s.status == "Denied" and s.code == "CO-29":
            st.decision, st.detail = "write_off_review", "denied: past the filing limit; a person decides whether to write it off"
        elif s.status == "Denied":
            st.decision, st.detail = "write_off_review", f"denied with {s.code or 'no code'}: {s.remark}"
        elif s.status.startswith("Pending - records"):
            f = records / f"{w['claim']}_treatment_notes.pdf"
            if f.exists():
                st.decision, st.detail, st.record = "send_records", f"the payer asks for records ({s.code}); send {f.name}", f.name
            else:
                st.decision, st.detail = "chase_records", f"the payer asks for records ({s.code}) and the notes aren't in the records folder"
        else:
            st.decision, st.detail = "wait", f"{s.status}: check again in a week"
        steps.append(st)
    return steps


def appeal_letter(step: Step, w: dict) -> str:
    return (f"Subject: Appeal for claim {step.claim_no} (our ref {step.claim}), date of service {w['date_of_service']}\n\n"
            f"The claim for member {w['member_id']} was denied with CO-197 (authorisation absent). The service was authorised "
            f"under {w['prior_auth']} before the visit. Please reprocess the claim with this authorisation.\n\n"
            "Lakeshore Physio Clinic, billing\n")


def as_dicts(items) -> list[dict]:
    return [asdict(i) for i in items]
