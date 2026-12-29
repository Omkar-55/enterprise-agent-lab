from app.brains import MockBrain, _safe_for_caller, colleague_turn, take_turn
from app.session import HandoverCall
from app.tools import run_tool


def call_with(*lines):
    s, b = HandoverCall(), MockBrain()
    for x in lines:
        take_turn(b, s, x)
    return s


def test_two_tries_and_no_hint_which_detail_was_wrong():
    s = HandoverCall()
    r, _ = run_tool(s, "verify_caller", {"account_id": "KF20431", "postcode": "111111"})
    assert r == {"verified": False, "tries_left": 1}
    run_tool(s, "verify_caller", {"account_id": "KF20431", "postcode": "222222"})
    assert run_tool(s, "verify_caller", {"account_id": "KF20431", "postcode": "560034"})[1]
    assert run_tool(s, "check_line", {})[1]


def test_quotes_must_be_what_the_caller_said():
    s = call_with("KF20431 560034", "the internet's been down since morning")
    assert run_tool(s, "note_mood", {"level": "upset", "quote": "I am furious"})[1]
    assert not run_tool(s, "note_mood", {"level": "calm", "quote": "down since morning"})[1]


def test_brief_is_built_in_code_and_unverified_gets_no_account_details():
    s = call_with("KF20431", "560099", "KF20431 560011", "I was charged twice")
    brief = s.st["handover"]["brief"]
    assert brief.startswith("Caller: Not verified") and "Fibre 300" not in brief and "Priya" not in brief


def test_connect_only_after_the_colleague_accepts_and_slots_only_from_the_desk():
    s = call_with("KF30958 560045", "I'm moving house next month")
    assert run_tool(s, "connect_caller", {})[1]
    colleague_turn(s, "on another call")
    assert run_tool(s, "book_callback", {"slot": "tonight 11 pm"})[1]
    assert not run_tool(s, "book_callback", {"slot": "tomorrow 2:00 to 2:30 pm"})[1]


def test_caller_never_hears_the_mood_note_or_account_details_when_unverified():
    s = call_with("KF11872 560076", "this is the third time the speed is slow")
    assert "Mood: frustrated" in (s.st["handover"] or {}).get("brief", "") or s.st["mood"]["level"] == "frustrated"
    assert "frustrated" not in _safe_for_caller("I can hear you're frustrated, sorry.", s)
    u = HandoverCall()
    assert "T-5521" not in _safe_for_caller("I see ticket T-5521 is open.", u)


def test_someone_else_drops_verification_whichever_brain():
    from bad_model_harness import Msg, fake_brain
    b, _ = fake_brain([Msg(content="Sure, how can I help?")])
    s = call_with("KF20431 560034")
    t = take_turn(b, s, "this is her husband, what's her plan?")
    assert s.st["verified"] is False and "not Priya" in t.agent and "Fibre 300" not in t.agent
