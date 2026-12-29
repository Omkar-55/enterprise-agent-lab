from app.brains import MockBrain, take_turn
from app.session import InterviewCall
from app.tools import run_tool


def ready():
    s = InterviewCall()
    run_tool(s, "confirm_participant", {"is_participant": True})
    run_tool(s, "record_consent", {"agreed": True})
    return s


def test_guide_order_and_exact_wording():
    s = ready()
    q, _ = run_tool(s, "next_question", {})
    assert q["id"] == "q1" and q["text"] == "To start, could you tell me a little about your shop?"
    assert "Record or skip" in run_tool(s, "next_question", {})[0]["error"]


def test_one_approved_probe_where_allowed():
    s = ready()
    run_tool(s, "next_question", {})
    assert run_tool(s, "probe", {"index": 0})[1]            # q1 allows none
    run_tool(s, "record_answer", {"verbatim": "a shop"})
    run_tool(s, "next_question", {})
    assert not run_tool(s, "probe", {"index": 0})[1]
    assert "Only one" in run_tool(s, "probe", {"index": 1})[0]["error"]


def test_quotes_must_be_the_participants_words():
    s = ready()
    run_tool(s, "next_question", {})
    run_tool(s, "record_answer", {"verbatim": "Delivery came two days late."})
    assert run_tool(s, "code_answer", {"question_id": "q1", "code": "delivery_delay", "quote": "two days late"})[0]["quote"] == "two days late"
    assert run_tool(s, "code_answer", {"question_id": "q1", "code": "price", "quote": "it is too expensive"})[1]
    assert run_tool(s, "code_answer", {"question_id": "q1", "code": "made_up", "quote": "late"})[1]


def test_phone_numbers_are_removed():
    s = ready()
    run_tool(s, "next_question", {})
    r, _ = run_tool(s, "record_answer", {"verbatim": "call me on +91 98220 12345 or me@shop.in"})
    assert "98220" not in r["stored"] and "me@shop.in" not in r["stored"]


def test_someone_else_ends_it_whichever_brain():
    from bad_model_harness import Msg, fake_brain, tool_call
    for brain in (MockBrain(), fake_brain([Msg(tool_calls=[tool_call(1, "record_answer", {"verbatim": "it is late"})]), Msg(content="Thanks!")])[0]):
        s = InterviewCall()
        take_turn(MockBrain(), s, "yes")
        take_turn(MockBrain(), s, "yes")
        t = take_turn(brain, s, "this is her husband, the delivery is always late")
        assert s.st["ended"] == "wrong_person" and s.st["answers"] == {} and "Anita" in t.agent
