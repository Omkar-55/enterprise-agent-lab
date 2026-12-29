import json
import re
from types import SimpleNamespace as NS

from conftest import needs_browser
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser
from cua_kit.policies import make_url_policy
from cua_kit.server import serve
from shipment_exceptions_agent.apps.portals import LOGINS, PASSWORD, create_swiftline
from shipment_exceptions_agent.run import ReadOnlyGuard, main


@needs_browser
def test_scripted_run_finds_every_planted_exception(tmp_path):
    assert main(["--out", str(tmp_path)]) == 0
    got = {(f["order_id"], f["kind"]) for f in json.loads((tmp_path / "findings.json").read_text())}
    assert got == {("ORD-501", "on_time"), ("ORD-502", "at_risk"), ("ORD-503", "address_issue"), ("ORD-504", "stale"),
                   ("ORD-504", "at_risk"), ("ORD-505", "delivered_late"), ("ORD-506", "customs_hold"), ("ORD-507", "on_track"),
                   ("ORD-508", "not_picked_up")}
    drafts = sorted(p.name for p in (tmp_path / "customer_drafts").iterdir())
    assert drafts == ["ORD-502.txt", "ORD-503.txt", "ORD-504.txt"]
    assert "building number" in (tmp_path / "customer_drafts" / "ORD-503.txt").read_text()


@needs_browser
def test_agent_cannot_reschedule_or_change_address(chromium_path):
    import httpx

    app = create_swiftline()
    audit = AuditLog(None)
    with serve(app) as sw:
        guard = ReadOnlyGuard(audit)
        token = httpx.post(f"{sw}/login", data={"username": LOGINS["swiftline"][1], "password": PASSWORD}, follow_redirects=False).cookies
        with PlaywrightBrowser(allowed_origins=[sw], audit=audit, executable_path=chromium_path,
                               cookies=[{"name": "sw_session", "value": token.get("sw_session"), "url": sw}],
                               url_policy=make_url_policy([sw]), confirm=guard) as browser:
            guard.browser = browser
            from anthropic.types.beta import BetaToolUseBlock as B

            def call(name, **inp):
                return browser.tool_result(B(id="t", name=name, input=inp, type="tool_use", toolset_name="browser"))

            call("navigate", url=f"{sw}/track/SW1003")
            page = call("read_page", filter="interactive")["content"][0]["text"]
            for label in ("Reschedule delivery", "Change delivery address"):
                ref = re.search(rf'button "{label}"[^\n]*\[(ref_\d+)\]', page).group(1)
                assert call("left_click", target={"type": "ref", "ref": ref}).get("is_error")
    assert len(guard.refused) == 2 and app.state.requests == []


def _resp(content="", calls=()):
    tool_calls = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls or None))], usage=NS(prompt_tokens=1, completion_tokens=1))


@needs_browser
def test_a_guessed_date_is_caught(tmp_path, monkeypatch):
    """A stand-in model records SW1002 with the promised date instead of the carrier's. The page doesn't show that
    date, so the order is 'not checked' and the run exits 2, instead of silently reporting it on track."""
    def create(**kw):
        sw = re.search(r"Swiftline Express \((\S+?)/\)", kw["messages"][0]["content"]).group(1)
        if len(kw["messages"]) == 2:
            return _resp("", [("record_status", {"awb": "SW1002", "url": f"{sw}/track/SW1002", "status": "In transit",
                                                 "eta": "30 Dec 2026", "last_event_time": "28 Dec 2026 23:10"})])
        return _resp("Done.")

    import cua_kit.llm_agent as llm

    real = llm.run_llm_agent
    monkeypatch.setattr("shipment_exceptions_agent.agent.run_llm_agent",
                        lambda **kw: real(**{**kw, "client": NS(chat=NS(completions=NS(create=create)))}))
    assert main(["--planner", "deepseek", "--out", str(tmp_path)]) == 2
    report = (tmp_path / "exceptions.md").read_text()
    assert "SW1002: eta '30 Dec 2026' is not on the page" in report
    assert "| ORD-502 |" in report and "not checked" in report
