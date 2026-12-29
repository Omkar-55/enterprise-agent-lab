import json
from types import SimpleNamespace as NS

from conftest import needs_browser
from cua_kit.approval import ApprovalGate
from cua_kit.driver import PlaywrightBrowser
from cua_kit.policies import make_url_policy
from cua_kit.server import serve
from helpdesk_crm_agent.agent import triage_with_model
from helpdesk_crm_agent.apps.portals import create_crm, create_helpdesk
from helpdesk_crm_agent.run import NEVER, _cookie, main


@needs_browser
def test_scripted_queue_is_triaged_by_the_rules(tmp_path):
    assert main(["--approval", "approve", "--out", str(tmp_path)]) == 0
    assert "Correct by the rules: 4/4" in (tmp_path / "report.md").read_text()


@needs_browser
def test_declined_replies_never_leave(tmp_path):
    assert main(["--approval", "deny", "--out", str(tmp_path)]) == 0  # triage and notes still correct
    tickets = json.loads((tmp_path / "tickets_after.json").read_text())
    assert all(t["replies"] == [] for t in tickets.values())
    assert all(t["notes"] for t in tickets.values())


@needs_browser
def test_session_lost_after_a_reply_is_checked_not_resent(tmp_path, monkeypatch):
    """A reply goes to the customer and the next page finds the session expired. The agent opens the ticket, sees the
    reply there, and does not send it again (the check counts exactly one reply per ticket)."""
    monkeypatch.setenv("CUA_FAULTS", json.dumps([{"kind": "timeout", "after_post": r"^/tickets/[^/]+/reply$", "times": 1}]))
    assert main(["--approval", "approve", "--out", str(tmp_path)]) == 0
    assert "Correct by the rules: 4/4" in (tmp_path / "report.md").read_text()
    assert "session_renewed" in (tmp_path / "audit.jsonl").read_text()


@needs_browser
def test_session_lost_at_add_note_is_redone_once(tmp_path, monkeypatch):
    monkeypatch.setenv("CUA_FAULTS", json.dumps([{"kind": "timeout", "on_post": r"^/tickets/[^/]+/note$", "times": 1}]))
    assert main(["--approval", "approve", "--out", str(tmp_path)]) == 0
    tickets = json.loads((tmp_path / "tickets_after.json").read_text())
    assert all(len(t["notes"]) == 1 for t in tickets.values())
    assert "session_renewed" in (tmp_path / "audit.jsonl").read_text()


def _resp(content="", calls=()):
    tool_calls = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls or None))], usage=NS(prompt_tokens=1, completion_tokens=1))


@needs_browser
def test_model_works_across_two_tabs(chromium_path):
    """A stand-in model opens the CRM in a second tab, reads the account, and triages in the first tab."""
    import re

    state = {"turn": 0}

    def create(*, messages, tools, **_):
        state["turn"] += 1
        state["tools"] = [t["function"]["name"] for t in tools]
        last = messages[-1].get("content", "") if messages[-1]["role"] == "tool" else ""
        ref = lambda pat: re.search(rf'{pat}[^\n]*\[(ref_\d+)\]', last).group(1)  # noqa: E731
        t = state["turn"]
        if t == 1:
            return _resp("", [("navigate", {"url": f"{hd}/tickets/T-5002"}), ("new_tab", {}),
                              ("navigate", {"url": f"{crm}/search?q=priya@lattice-bikes.example"}), ("get_page_text", {})])
        if t == 2:
            assert "Lattice Bikes" in last
            return _resp("", [("navigate", {"url": f"{crm}/accounts/A-202"}), ("get_page_text", {})])
        if t == 3:
            assert "Growth" in last and "tab_2 [active]" in last
            return _resp("", [("switch_tab", {"tab_id": "tab_1"}), ("read_page", {"filter": "interactive"})])
        if t == 4:
            return _resp("", [("form_input", {"ref": ref('combobox "Priority"'), "value": "P3"}),
                              ("form_input", {"ref": ref('combobox "Queue"'), "value": "Standard support"}),
                              ("left_click", {"ref": ref('button "Save triage"')})])
        return _resp("Done.")

    app = create_helpdesk()
    with serve(app) as hd, serve(create_crm()) as crm:
        gate = ApprovalGate(mode="deny", consequential_actions={"send-reply"}, label_pattern=NEVER)
        with PlaywrightBrowser(allowed_origins=[hd, crm], executable_path=chromium_path, confirm=gate,
                               cookies=[_cookie(hd, "hd_session", "agent.l1"), _cookie(crm, "crm_session", "support.reader")],
                               url_policy=make_url_policy([hd, crm])) as browser:
            gate.browser = browser
            triage_with_model(browser, hd, crm, "T-5002", planner="openrouter", client=NS(chat=NS(completions=NS(create=create))), verbose=False)
            assert browser.tab_ids == ["tab_1", "tab_2"]
    assert {"new_tab", "switch_tab", "list_tabs"} <= set(state["tools"])
    t = app.state.tickets["T-5002"]
    assert (t["priority"], t["queue"]) == ("P3", "Standard support")
