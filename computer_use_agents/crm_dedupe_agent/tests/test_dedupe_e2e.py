import json
import re
from types import SimpleNamespace as NS

from conftest import needs_browser
from crm_dedupe_agent.agent import read_scripted
from crm_dedupe_agent.run import main


@needs_browser
def test_scripted_merges_with_approval(tmp_path):
    asked = []
    assert main(["--out", str(tmp_path)], ask=lambda q: asked.append(q) or True) == 0
    assert len(asked) == 3 and "can't be undone" in asked[0] and "Owner conflict" in asked[2]
    after = {a["id"]: a for a in json.loads((tmp_path / "accounts_after.json").read_text())}
    assert len(after) == 11 and "ACC-1009" not in after and "ACC-1012" in after and "ACC-1014" in after
    assert after["ACC-1004"]["phone"] == "044 4300 1199" and after["ACC-1007"]["open_opps"] == "2"
    assert "| M2 | ACC-1004 | ACC-1011 |" in (tmp_path / "report.md").read_text()


@needs_browser
def test_declined_merges_change_nothing(tmp_path):
    assert main(["--out", str(tmp_path), "--approval", "deny"]) == 0
    after = json.loads((tmp_path / "accounts_after.json").read_text())
    assert len(after) == 14
    assert {m["outcome"] for m in json.loads((tmp_path / "plan.json").read_text())["merges"]} == {"declined"}


@needs_browser
def test_session_lost_after_a_merge_is_checked_not_redone(tmp_path, monkeypatch):
    """The merge goes through and the next page finds the session expired. The agent opens the duplicate's page, sees it
    is gone, and moves on: one merge per pair, all three done."""
    monkeypatch.setenv("CUA_FAULTS", json.dumps([{"kind": "timeout", "after_post": "^/merge$", "times": 1}]))
    asked = []
    assert main(["--out", str(tmp_path)], ask=lambda q: asked.append(q) or True) == 0
    assert len(asked) == 3
    assert {m["outcome"] for m in json.loads((tmp_path / "plan.json").read_text())["merges"]} == {"done"}
    assert len(json.loads((tmp_path / "accounts_after.json").read_text())) == 11
    assert "session_renewed" in (tmp_path / "audit.jsonl").read_text()


@needs_browser
def test_session_lost_at_the_merge_button_is_redone_once_without_asking_again(tmp_path, monkeypatch):
    """The merge click hits an expired session, so nothing merged. The duplicate still exists, so the agent redoes that
    merge once, on the approval the person already gave."""
    monkeypatch.setenv("CUA_FAULTS", json.dumps([{"kind": "timeout", "on_post": "^/merge$", "times": 1}]))
    asked = []
    assert main(["--out", str(tmp_path)], ask=lambda q: asked.append(q) or True) == 0
    assert len(asked) == 3
    assert {m["outcome"] for m in json.loads((tmp_path / "plan.json").read_text())["merges"]} == {"done"}
    assert "redone after the session expired" in (tmp_path / "audit.jsonl").read_text()


def _resp(content="", calls=()):
    tool_calls = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls or None))], usage=NS(prompt_tokens=1, completion_tokens=1))


@needs_browser
def test_gate_refuses_unplanned_merges_and_wrong_field_choices(tmp_path, monkeypatch):
    """A stand-in model merges the two Sunrise Foods (different companies), then does the Bluewave merge without
    taking the newer phone number. Both submits are refused; the CRM is unchanged."""
    state = {"turn": 0}

    def create(**kw):
        state["turn"] += 1
        msgs = kw["messages"]
        crm = re.search(r"at (http://\S+?)\.\s", msgs[0]["content"]).group(1)
        click = lambda: ("left_click", {"ref": re.search(r'button "Merge accounts"[^\n]*\[(ref_\d+)\]', msgs[-1]["content"]).group(1)})
        script = {1: [("navigate", {"url": f"{crm}/merge?master=ACC-1006&other=ACC-1012"})], 2: [("read_page", {"filter": "interactive"})],
                  4: [("navigate", {"url": f"{crm}/merge?master=ACC-1004&other=ACC-1011"})], 5: [("read_page", {"filter": "interactive"})]}
        if state["turn"] in (3, 6):
            return _resp("", [click()])
        return _resp("", script[state["turn"]]) if state["turn"] in script else _resp("Done.")

    import cua_kit.llm_agent as llm

    real = llm.run_llm_agent
    monkeypatch.setattr("crm_dedupe_agent.run.read_with_model", lambda browser, crm, **kw: read_scripted(browser, crm))
    monkeypatch.setattr("crm_dedupe_agent.agent.run_llm_agent",
                        lambda **kw: real(**{**kw, "client": NS(chat=NS(completions=NS(create=create)))}))
    assert main(["--planner", "deepseek", "--approval", "approve", "--out", str(tmp_path)]) == 1
    refused = json.loads((tmp_path / "plan.json").read_text())["refused"]
    assert refused == ["merge ACC-1012 into ACC-1006: not a planned merge", "M2 with different field choices (Phone from ACC-1004)"]
    assert len(json.loads((tmp_path / "accounts_after.json").read_text())) == 14


@needs_browser
def test_misread_accounts_stop_the_run(tmp_path, monkeypatch):
    def misread(browser, crm, **kw):
        rows, n = read_scripted(browser, crm)
        rows[10]["gstin"] = "33AAFFB2210K1Z1"  # a model "fills in" Bluewave's GSTIN on the duplicate
        return rows, n

    monkeypatch.setattr("crm_dedupe_agent.run.read_with_model", misread)
    assert main(["--planner", "deepseek", "--approval", "approve", "--out", str(tmp_path)]) == 2
    assert "ACC-1011: not on the accounts page as recorded" in (tmp_path / "report.md").read_text()
