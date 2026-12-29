import json
import re
from pathlib import Path
from types import SimpleNamespace as NS

import yaml

from conftest import needs_browser
from job_posting_agent.agent import post_scripted
from job_posting_agent.run import main


@needs_browser
def test_scripted_posting_with_approval(tmp_path):
    asked = []
    assert main(["--out", str(tmp_path)], ask=lambda q: asked.append(q) or True) == 0
    assert len(asked) == 2 and "WorkNest" in asked[0] and "dropped Stakeholder management" in asked[1]
    live = json.loads((tmp_path / "result.json").read_text())["live"]
    assert live["worknest"]["problems"] == [] and live["hireloop"]["problems"] == []


@needs_browser
def test_declined_publish_leaves_nothing_live(tmp_path):
    assert main(["--out", str(tmp_path), "--approval", "deny"]) == 0
    r = json.loads((tmp_path / "result.json").read_text())
    assert r["live"] == {} and {d["decision"] for d in r["decisions"].values()} == {"declined"}


@needs_browser
def test_session_lost_after_publish_is_checked_not_posted_twice(tmp_path, monkeypatch):
    """HireLoop creates a new posting on every publish. The publish goes through and the next page finds the session
    expired: the agent looks at the board's own list of live postings, sees the job, and does not publish it again."""
    monkeypatch.setenv("CUA_FAULTS", json.dumps([{"kind": "timeout", "after_post": "^/post/publish$", "times": 1}]))
    assert main(["--out", str(tmp_path), "--approval", "approve"]) == 0
    r = json.loads((tmp_path / "result.json").read_text())
    assert r["postings_per_board"] == {"worknest": 1, "hireloop": 1}
    assert "confirmed on the board" in r["outcome"]["hireloop"]


@needs_browser
def test_session_lost_at_publish_is_redone_once_on_the_same_approval(tmp_path, monkeypatch):
    monkeypatch.setenv("CUA_FAULTS", json.dumps([{"kind": "timeout", "on_post": "^/post/publish$", "times": 1}]))
    asked = []
    assert main(["--out", str(tmp_path)], ask=lambda q: asked.append(q) or True) == 0
    r = json.loads((tmp_path / "result.json").read_text())
    assert r["postings_per_board"] == {"worknest": 1, "hireloop": 1} and len(asked) == 2
    assert "redone after the session expired" in (tmp_path / "audit.jsonl").read_text()


def test_board_that_cannot_take_the_spec_is_skipped(tmp_path):
    spec = yaml.safe_load((Path(__file__).parents[1] / "job_spec.yaml").read_text())
    spec["salary_lpa"] = {"min": 28, "max": 36}
    p = tmp_path / "spec.yaml"
    p.write_text(yaml.safe_dump(spec))
    from job_posting_agent.mapping import plan

    assert "bands" in plan(spec)["hireloop"].blocked


def _resp(content="", calls=()):
    tool_calls = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls or None))], usage=NS(prompt_tokens=1, completion_tokens=1))


@needs_browser
def test_publish_is_refused_when_the_preview_drifts_from_the_spec(tmp_path, monkeypatch):
    """A stand-in model leaves HireLoop's 'Hide salary' box ticked, then presses Publish. The gate reads the board's
    own preview, sees 'Hidden' where the spec has the pay range, and refuses; nothing goes live on HireLoop."""
    state = {"turn": 0, "refs": {}}

    def ref(page, role, name):
        return re.search(rf'{role} "{name}[^"]*"[^\n]*\[(ref_\d+)\]', page).group(1)

    def create(**kw):
        state["turn"] += 1
        msgs, t = kw["messages"], state["turn"]
        hl = re.search(r"HireLoop \((\S+?)/post\)", msgs[0]["content"]).group(1)
        last = msgs[-1]["content"] if isinstance(msgs[-1]["content"], str) else ""
        if t == 1:
            return _resp("", [("navigate", {"url": f"{hl}/post"})])
        if t in (2, 4, 6, 8):
            return _resp("", [("read_page", {"filter": "all"})])
        if t == 3:
            return _resp("", [("form_input", {"ref": ref(last, "textbox", "Role title"), "value": "Senior Product Manager, Fleet Platform"}),
                              ("form_input", {"ref": ref(last, "combobox", "Category"), "value": "Product Management"}),
                              ("form_input", {"ref": ref(last, "combobox", "City"), "value": "Bengaluru"}),
                              ("form_input", {"ref": ref(last, "combobox", "Work mode"), "value": "Hybrid"}),
                              ("left_click", {"ref": ref(last, "button", "Next")})])
        if t == 5:
            return _resp("", [("form_input", {"ref": ref(last, "combobox", "Experience"), "value": "5-8 years"}),
                              ("form_input", {"ref": ref(last, "combobox", "Salary band"), "value": "₹30-40 LPA"}),
                              ("left_click", {"ref": ref(last, "button", "Next")})])  # forgot to untick Hide salary
        if t == 7:
            from job_posting_agent.mapping import load_spec

            spec = load_spec(Path(__file__).parents[1] / "job_spec.yaml")
            return _resp("", [("form_input", {"ref": ref(last, "textbox", "Skills"), "value": "Product discovery, B2B SaaS, Telematics, SQL, Experimentation"}),
                              ("form_input", {"ref": ref(last, "textbox", "Description"), "value": spec["description_short"].strip()}),
                              ("left_click", {"ref": ref(last, "button", "Preview")})])
        if t == 9:
            return _resp("", [("left_click", {"ref": ref(last, "button", "Publish posting")})])
        return _resp("Done.")

    import cua_kit.llm_agent as llm

    real = llm.run_llm_agent
    monkeypatch.setattr("job_posting_agent.agent.run_llm_agent",
                        lambda **kw: real(**{**kw, "client": NS(chat=NS(completions=NS(create=create)))}))
    assert main(["--planner", "deepseek", "--approval", "approve", "--out", str(tmp_path)]) == 1
    r = json.loads((tmp_path / "result.json").read_text())
    assert "hireloop" not in r["live"]
    assert any('salary: shows "Hidden", spec says "₹30-40 LPA"' in w for w in r["refused"])
