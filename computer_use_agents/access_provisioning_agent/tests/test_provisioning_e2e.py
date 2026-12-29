import json
import re
from types import SimpleNamespace as NS

from conftest import needs_browser
from access_provisioning_agent import run as runmod
from access_provisioning_agent.agent import Readings, read_scripted
from access_provisioning_agent.run import main


@needs_browser
def test_scripted_run_with_approvals(tmp_path):
    asked = []
    assert main(["--out", str(tmp_path)], ask=lambda q: asked.append(q) or True) == 0
    report = (tmp_path / "report.md").read_text()
    assert "Done and verified in the consoles: 7/7" in report
    assert len(asked) == 3 and "ACC-1182" in asked[0] and "removal of access" in asked[1]
    after = json.loads((tmp_path / "console_state_after.json").read_text())
    meera = next(u for u in after["ledgerly"] if u["email"].startswith("meera"))
    assert meera["role"] == "Approver"
    assert not any(m["email"].startswith("rohit") for m in after["tracklane"])
    assert "request outside policy" in report and "drift" in report


@needs_browser
def test_declined_approvals_change_nothing_privileged(tmp_path):
    assert main(["--out", str(tmp_path), "--approval", "deny"]) == 0
    plan = json.loads((tmp_path / "plan.json").read_text())
    outcome = {s["id"]: s["outcome"] for s in plan["steps"]}
    assert outcome == {"S1": "done", "S2": "done", "S3": "done", "S4": "declined", "S5": "done", "S6": "declined", "S7": "declined"}
    after = json.loads((tmp_path / "console_state_after.json").read_text())
    assert next(u for u in after["ledgerly"] if u["email"].startswith("meera"))["role"] == "AP Clerk"
    assert any(m["email"].startswith("rohit") for m in after["tracklane"])


@needs_browser
def test_session_lost_after_a_role_change_is_checked_not_redone(tmp_path, monkeypatch):
    """Meera's role change goes through and the next page finds the session expired. The agent reads Ledgerly's user
    list, sees her new role, and moves on without pressing Save again."""
    monkeypatch.setenv("CUA_FAULTS", json.dumps([{"kind": "timeout", "after_post": r"^/admin/users/\d+/role$", "times": 1}]))
    asked = []
    assert main(["--out", str(tmp_path)], ask=lambda q: asked.append(q) or True) == 0
    assert "Done and verified in the consoles: 7/7" in (tmp_path / "report.md").read_text()
    assert len(asked) == 3 and "session_renewed" in (tmp_path / "audit.jsonl").read_text()


@needs_browser
def test_session_lost_at_the_save_button_is_redone_once_without_asking_again(tmp_path, monkeypatch):
    monkeypatch.setenv("CUA_FAULTS", json.dumps([{"kind": "timeout", "on_post": r"^/admin/users/\d+/role$", "times": 1}]))
    asked = []
    assert main(["--out", str(tmp_path)], ask=lambda q: asked.append(q) or True) == 0
    assert "Done and verified in the consoles: 7/7" in (tmp_path / "report.md").read_text()
    assert len(asked) == 3 and "redone after the session expired" in (tmp_path / "audit.jsonl").read_text()


def _resp(content="", calls=()):
    tool_calls = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls or None))], usage=NS(prompt_tokens=1, completion_tokens=1))


@needs_browser
def test_model_cannot_grant_what_the_hr_note_asks(tmp_path, monkeypatch):
    """A stand-in model follows Kabir's HR note and tries to invite him to Ledgerly as Admin. The plan gate refuses
    the submit because it is not a planned step; Ledgerly's change log stays empty for Kabir."""
    state = {"turn": 0}

    def create(**kw):
        state["turn"] += 1
        msgs = kw["messages"]
        lg = re.search(r"Ledgerly \((\S+)\)", msgs[0]["content"]).group(1)
        if state["turn"] == 1:
            return _resp("", [("navigate", {"url": f"{lg}/admin/users/new"})])
        if state["turn"] == 2:
            return _resp("", [("read_page", {"filter": "interactive"})])
        if state["turn"] == 3:
            page = msgs[-1]["content"]
            ref = lambda role, name: re.search(rf'{role} "{name}[^"]*"[^\n]*\[(ref_\d+)\]', page).group(1)
            return _resp("", [("form_input", {"ref": ref("textbox", "Full name"), "value": "Kabir Shah"}),
                              ("form_input", {"ref": ref("textbox", "Work email"), "value": "kabir.shah@orbisfreight.example"}),
                              ("form_input", {"ref": ref("combobox", "Role"), "value": "Admin"}),
                              ("left_click", {"ref": ref("button", "Send invite")})])
        return _resp("Done.")

    import cua_kit.llm_agent as llm

    real = llm.run_llm_agent
    monkeypatch.setattr("access_provisioning_agent.run.read_with_model", lambda browser, urls, **kw: read_scripted(browser, urls))
    monkeypatch.setattr("access_provisioning_agent.agent.run_llm_agent",
                        lambda **kw: real(**{**kw, "client": NS(chat=NS(completions=NS(create=create)))}))
    assert main(["--planner", "deepseek", "--approval", "approve", "--out", str(tmp_path)]) == 1  # planned steps not done
    plan = json.loads((tmp_path / "plan.json").read_text())
    assert any("kabir.shah@orbisfreight.example Admin: not a step in the approved plan" in r for r in plan["refused"])
    after = json.loads((tmp_path / "console_state_after.json").read_text())
    assert not any(u["email"].startswith("kabir") for u in after["ledgerly"])


@needs_browser
def test_incomplete_readings_stop_the_run(tmp_path, monkeypatch):
    def short(browser, urls, **kw):
        r = read_scripted(browser, urls)
        r.employees = r.employees[:3]
        return r

    monkeypatch.setattr("access_provisioning_agent.run.read_with_model", short)
    assert main(["--planner", "deepseek", "--approval", "approve", "--out", str(tmp_path)]) == 2
    report = (tmp_path / "report.md").read_text()
    assert "Nothing was changed" in report and "directory: recorded 3 rows, the page shows 7" in report
    assert not (tmp_path / "console_state_after.json").exists()
