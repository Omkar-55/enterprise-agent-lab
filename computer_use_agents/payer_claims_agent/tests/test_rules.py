from payer_claims_agent.rules import HERE, Status, decide, load_worklist

W = load_worklist()
REC = HERE / "records"


def _one(claim, **s):
    return {st.claim: st for st in decide(W, {claim: Status(claim, **s)}, REC)}[claim]


def test_paid_in_full_is_closed_and_short_payment_is_disputed():
    assert _one("LPC-24051", found=True, status="Paid", paid="₹2,600").decision == "closed"
    st = _one("LPC-24052", found=True, status="Paid", paid="₹1,900", code="CO-45")
    assert st.decision == "underpaid" and "₹1,900 of the expected ₹2,300" in st.detail


def test_prior_auth_denial_is_appealed_only_when_we_hold_the_authorisation():
    assert _one("LPC-24053", found=True, status="Denied", code="CO-197").decision == "appeal"
    assert _one("LPC-24051", found=True, status="Denied", code="CO-197").decision == "write_off_review"


def test_records_are_sent_only_when_the_notes_are_in_the_folder():
    assert _one("LPC-24054", found=True, status="Pending - records requested", code="N706").record == "LPC-24054_treatment_notes.pdf"
    assert _one("LPC-24061", found=True, status="Pending - records requested", code="N706").decision == "chase_records"


def test_missing_claim_is_resubmitted_and_filing_limit_goes_to_a_person():
    assert _one("LPC-24055", found=False).decision == "resubmit"
    assert _one("LPC-24064", found=True, status="Denied", code="CO-29").decision == "write_off_review"
