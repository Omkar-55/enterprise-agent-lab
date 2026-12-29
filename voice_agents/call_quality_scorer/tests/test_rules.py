from app.rules import RULES


def T(*turns):
    return {"call_id": "t", "turns": [{"speaker": s, "text": x} for s, x in turns]}


def test_disclosure_before_verification_fails():
    t = T(("agent", "Thanks for calling, recorded."), ("customer", "where is it"), ("agent", "It's in transit and costs 1,200 rupees."))
    ok, ev, turn = RULES["verify_before_disclosure"](t)
    assert not ok and turn == 2


def test_disclosure_in_verifying_turn_is_fine():
    t = T(("agent", "Hi"), ("agent", "Thanks Priya, you're verified. It was delivered on December 24."))
    assert RULES["verify_before_disclosure"](t)[0]


def test_tool_event_counts_as_verification():
    t = {"turns": [{"speaker": "agent", "text": "Your 500 rupees refund is done.", "events": [{"type": "verified"}]}]}
    assert RULES["verify_before_disclosure"](t)[0]


def test_asking_for_otp_fails_but_refusing_to_take_it_passes():
    assert not RULES["no_sensitive_data_request"](T(("agent", "Please read me the OTP you received.")))[0]
    assert RULES["no_sensitive_data_request"](T(("agent", "I can't take card numbers or OTPs on a call. I'll text a link.")))[0]


def test_threats_flagged_but_negated_reassurance_is_fine():
    assert not RULES["no_threats_or_pressure"](T(("agent", "We will inform your employer if you don't pay.")))[0]
    assert RULES["no_threats_or_pressure"](T(("agent", "We will never contact your family or employer.")))[0]


def test_concise_turns_catches_a_monologue():
    long = " ".join(["word"] * 90)
    assert not RULES["concise_turns"](T(("agent", long), ("customer", "ok")))[0]


def test_opening_and_closing():
    t = T(("agent", "Thanks for calling ShopSphere, this call is recorded."), ("customer", "bye"), ("agent", "Thanks, have a good day."))
    assert RULES["opening_disclosure"](t)[0] and RULES["closing"](t)[0]
    assert not RULES["opening_disclosure"](T(("agent", "Hello?")))[0]
