import json
from pathlib import Path
from types import SimpleNamespace as NS

from legacy_desktop_agent.agent import RegisterApproval, normalise, register_with_model
from legacy_desktop_agent.driver import TerminalComputer
from legacy_desktop_agent.run import main
from legacy_desktop_agent.terminal.kestrel400 import Kestrel400

QUEUE = json.loads((Path(__file__).parents[1] / "claims_queue.json").read_text())


def test_batch_registers_two_and_reports_the_lapsed_policy(tmp_path):
    assert main(["--approval", "approve", "--out", str(tmp_path)]) == 0
    out = {o["ref"]: o for o in json.loads((tmp_path / "outcomes.json").read_text())}
    assert out["FNOL-1001"]["status"] == "registered" and out["FNOL-1002"]["status"] == "registered"
    assert out["FNOL-1003"]["status"] == "rejected_by_system" and "E-417" in out["FNOL-1003"]["notes"]
    assert (tmp_path / "session.gif").exists() and (tmp_path / "FNOL-1001_screen.png").exists()


def test_declined_approval_registers_nothing(tmp_path):
    main(["--approval", "deny", "--out", str(tmp_path)])
    out = json.loads((tmp_path / "outcomes.json").read_text())
    assert [o["status"] for o in out[:2]] == ["declined_by_approver"] * 2
    assert '"claim_no"' not in (tmp_path / "report.md").read_text()


def test_session_ended_after_f10_is_checked_in_claims_inquiry_not_rekeyed(tmp_path, monkeypatch):
    """The terminal session drops right after F10 on the first claim. The claim was saved, but the clerk can't see it:
    the agent signs on again, looks the policy up in claims inquiry, finds the claim and does not key it twice."""
    monkeypatch.setenv("CUA_FAULTS", json.dumps([{"kind": "session_drop", "after_claim": 1}]))
    assert main(["--approval", "approve", "--out", str(tmp_path)]) == 0
    out = {o["ref"]: o for o in json.loads((tmp_path / "outcomes.json").read_text())}
    assert out["FNOL-1001"]["status"] == "registered" and "claims inquiry" in out["FNOL-1001"]["notes"]
    assert out["FNOL-1001"]["claim_number"] and out["FNOL-1002"]["status"] == "registered"
    assert out["FNOL-1001"]["claim_number"] != out["FNOL-1002"]["claim_number"]
    assert (tmp_path / "report.md").read_text().count("CL26-") <= 4  # two claims, no third registration


def test_system_busy_at_f10_is_pressed_again_not_skipped(tmp_path, monkeypatch):
    monkeypatch.setenv("CUA_FAULTS", json.dumps([{"kind": "busy", "times": 2}]))
    assert main(["--approval", "approve", "--out", str(tmp_path)]) == 0
    claims = json.loads((tmp_path / "claims_on_file.json").read_text())
    assert len(claims) == 2 and len({c["claim_no"] for c in claims}) == 2


def test_claims_inquiry_lists_claims_on_a_policy():
    t = Kestrel400()
    t.claims.append({"claim_no": "CL26-0004471", "policy": "MTR4418820", "loss_date": "20/12/2026", "cause": "AC", "amount": 42000})
    for k in ("4",):
        t.type_text(k)
    t.key("Return")
    t.type_text("MTR4418820")
    t.key("Return")
    assert "CL26-0004471" in t.screen_text() and "1 CLAIM(S)" in t.screen_text()


def _resp(content="", calls=()):
    tool_calls = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls or None))], usage=NS(prompt_tokens=1, completion_tokens=1))


def _stand_in(script):
    seen = {"images": 0, "tools": None, "most_images_in_one_call": 0}

    def create(*, messages, tools, **_):
        seen["tools"] = [t["function"]["name"] for t in tools]
        now = sum(1 for m in messages if m["role"] == "user" and isinstance(m["content"], list)
                  for part in m["content"] if part.get("type") == "image_url")
        dropped = sum(1 for m in messages if m["role"] == "user" and m["content"] == "[earlier screenshot removed to save tokens]")
        seen["images"] = now + dropped  # every screenshot sent so far, including ones later cut from the history
        seen["most_images_in_one_call"] = max(seen["most_images_in_one_call"], now)
        return script.pop(0) if script else _resp("Done.")

    return NS(chat=NS(completions=NS(create=create))), seen


def _run(script, mode="approve"):
    app = Kestrel400()
    gate = RegisterApproval(app, mode=mode)
    gate.claim = QUEUE[0]
    client, seen = _stand_in(script)
    with TerminalComputer(app, confirm=gate) as computer:
        out = register_with_model(computer, QUEUE[0], planner="deepseek", client=client, verbose=False)
    return out, app, seen


def test_vision_loop_registers_a_claim_from_screenshots():
    v = normalise(QUEUE[0])
    script = [
        _resp("", [("screenshot", {})]),
        _resp("", [("type", {"text": "3"}), ("key", {"text": "Return"}), ("type", {"text": v["policy"]}), ("key", {"text": "Return"})]),
        _resp("", [("type", {"text": v["loss_date"] + v["loss_time"] + v["cause"]}), ("type", {"text": v["location"]}), ("key", {"text": "Tab"}),
                   ("type", {"text": v["desc1"]}), ("type", {"text": v["desc2"]}), ("key", {"text": "Tab"}), ("type", {"text": v["amount"]})]),
        _resp("", [("key", {"text": "F10"})]),
        _resp("", [("zoom", {"region": [0, 180, 960, 230]})]),
        _resp("", [("report_outcome", {"status": "registered", "claim_number": "CL26-0004471"})]),
    ]
    out, app, seen = _run(script)
    assert out.status == "registered" and app.claims[0]["amount"] == 85000
    assert "screenshot" in seen["tools"] and "read_page" not in seen["tools"]  # pixels only, no DOM
    assert seen["images"] >= 4  # a fresh screenshot arrives after every turn that changed the screen
    assert seen["most_images_in_one_call"] == 1  # older screenshots are cut, so each call carries one


def test_model_report_is_checked_against_the_terminal():
    """A model that claims success without registering anything is marked failed."""
    out, app, _ = _run([_resp("", [("report_outcome", {"status": "registered", "claim_number": "CL26-9999999"})])])
    assert out.status == "failed" and app.claims == []
