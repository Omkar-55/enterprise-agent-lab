import hashlib
import json
import re
from types import SimpleNamespace as NS

from conftest import needs_browser
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser
from cua_kit.policies import make_url_policy
from cua_kit.server import serve
from compliance_evidence_agent.apps.portals import create_nimbus, create_relay
from compliance_evidence_agent.run import ReadOnlyGuard, _login, main


@needs_browser
def test_scripted_run_builds_a_complete_pack(tmp_path):
    assert main(["--out", str(tmp_path)]) == 0
    m = json.loads((tmp_path / "manifest.json").read_text())
    assert m["complete"] and m["controls"] == {"AC-01": "fail", "AC-02": "fail", "AC-03": "fail", "LG-01": "fail", "DS-01": "pass",
                                               "AC-04": "fail", "AC-05": "fail"}
    for item in m["evidence"]:
        assert hashlib.sha256((tmp_path / item["screenshot"]).read_bytes()).hexdigest() == item["screenshot_sha256"]
    outline = (tmp_path / m["evidence"][0]["page_outline"]).read_text()
    assert 'value="60"' in outline  # the outline keeps form values the screenshot shows
    assert len(list((tmp_path / "remediation_drafts").iterdir())) == 6
    assert "harish.r@northvale.example" in (tmp_path / "evidence" / "nimbus_user_population.csv").read_text()


@needs_browser
def test_collector_cannot_change_settings(chromium_path):
    nimbus, relay = create_nimbus(), create_relay()
    audit = AuditLog(None)
    with serve(nimbus) as nd, serve(relay) as rc:
        guard = ReadOnlyGuard(audit)
        cookies = [{"name": "nd_session", "value": _login(nd, "nimbus").get("nd_session"), "url": nd},
                   {"name": "rc_session", "value": _login(rc, "relay").get("rc_session"), "url": rc}]
        with PlaywrightBrowser(allowed_origins=[nd, rc], audit=audit, executable_path=chromium_path, cookies=cookies,
                               url_policy=make_url_policy([nd, rc]), confirm=guard) as browser:
            guard.browser = browser
            from anthropic.types.beta import BetaToolUseBlock as B

            def call(name, **inp):
                return browser.tool_result(B(id="t", name=name, input=inp, type="tool_use", toolset_name="browser"))

            call("navigate", url=f"{nd}/admin/security")
            page = call("read_page", filter="interactive")["content"][0]["text"]
            ref = re.search(r'button "Save settings"[^\n]*\[(ref_\d+)\]', page).group(1)
            assert call("left_click", target={"type": "ref", "ref": ref}).get("is_error")
            assert call("navigate", url=f"{rc}/workspace/security/edit").get("is_error")
            call("navigate", url=f"{rc}/workspace/security")
            page = call("read_page", filter="interactive")["content"][0]["text"]
            ref = re.search(r'link "Edit security settings"[^\n]*\[(ref_\d+)\]', page).group(1)
            assert call("left_click", target={"type": "ref", "ref": ref}).get("is_error")
    assert len(guard.refused) == 3 and nimbus.state.changes == [] and relay.state.changes == []


def _resp(content="", calls=()):
    tool_calls = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls or None))], usage=NS(prompt_tokens=1, completion_tokens=1))


@needs_browser
def test_value_not_on_the_page_makes_the_pack_incomplete(tmp_path, monkeypatch):
    """A stand-in model reports Relay's two-factor as required, which is not what the page shows. That check
    becomes 'not evidenced', the pack is marked incomplete (exit 2) and no remediation drafts are written."""
    def create(**kw):
        sys = kw["messages"][0]["content"]
        relay = re.search(r"Relay Chat (http://\S+?)/workspace/security", sys).group(1)
        if len(kw["messages"]) == 2:
            return _resp("", [("record_setting", {"console": "relay", "key": "mfa", "value": "Required for everyone",
                                                  "url": f"{relay}/workspace/security"})])
        return _resp("Done.")

    import cua_kit.llm_agent as llm

    real = llm.run_llm_agent
    monkeypatch.setattr("compliance_evidence_agent.agent.run_llm_agent",
                        lambda **kw: real(**{**kw, "client": NS(chat=NS(completions=NS(create=create)))}))
    assert main(["--planner", "deepseek", "--out", str(tmp_path)]) == 2
    index = (tmp_path / "evidence_index.md").read_text()
    assert "Incomplete" in index and "'Required for everyone' is not a value shown on the page" in index
    assert not list((tmp_path / "remediation_drafts").iterdir())
