import json
from types import SimpleNamespace as NS

from conftest import needs_browser
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser
from cua_kit.policies import make_url_policy
from cua_kit.server import serve
from settlement_recon_agent.apps.portals import create_bank
from settlement_recon_agent.run import ReadOnlyGuard, _cookie, main


@needs_browser
def test_scripted_run_end_to_end(tmp_path):
    assert main(["--out", str(tmp_path)]) == 0
    report = (tmp_path / "recon_report.md").read_text()
    assert "| Shortfall | 48,658.77 |" in report
    assert "missing credit | S-1007" in report and "amount mismatch | S-1011" in report
    collected = json.loads((tmp_path / "collected.json").read_text())
    assert collected["portal_totals"] == {"gateway": 15, "bank": 16}
    assert (tmp_path / "draft_emails" / "payflow_settlement_query.txt").exists()


def _resp(content="", calls=()):
    tool_calls = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls or None))], usage=NS(prompt_tokens=1, completion_tokens=1))


@needs_browser
def test_agent_cannot_move_money(chromium_path):
    """Opening the transfer page, or pressing a pay control, is refused before it runs."""
    import re

    app = create_bank()
    audit = AuditLog(None)
    with serve(app) as bk:
        guard = ReadOnlyGuard(audit)
        with PlaywrightBrowser(allowed_origins=[bk], audit=audit, executable_path=chromium_path,
                               cookies=[_cookie(bk, "kb_session", "halcyon.fin")], url_policy=make_url_policy([bk]),
                               confirm=guard) as browser:
            guard.browser = browser
            from anthropic.types.beta import BetaToolUseBlock as B

            def call(name, **inp):
                return browser.tool_result(B(id="t", name=name, input=inp, type="tool_use", toolset_name="browser"))

            assert call("navigate", url=f"{bk}/transfer").get("is_error")
            call("navigate", url=f"{bk}/statement")
            page = call("read_page", filter="interactive")["content"][0]["text"]
            ref = re.search(r'link "Transfer funds"[^\n]*\[(ref_\d+)\]', page).group(1)
            assert call("left_click", target={"type": "ref", "ref": ref}).get("is_error")
            assert "/statement" in browser.page.url
    assert len(guard.refused) == 2 and app.state.transfers == []


@needs_browser
def test_model_that_skips_pages_is_flagged(tmp_path, monkeypatch):
    """A model that records one page and stops: the totals check marks the run incomplete (exit code 2)."""
    turns = iter(range(1, 20))

    def create(**_):
        t = next(turns)
        if t == 1:
            return _resp("", [("record_settlements", {"rows": [{"id": "S-1001", "date": "15/12/2026", "gross": "52,000.00",
                                                                "fees": "1,227.20", "net": "50,772.80", "utr": "PFLW26122001"}]}),
                               ("record_portal_total", {"source": "gateway", "total": 15}),
                               ("record_portal_total", {"source": "bank", "total": 16})])
        return _resp("Done.")

    import cua_kit.llm_agent as llm

    real = llm.run_llm_agent
    monkeypatch.setattr("settlement_recon_agent.agent.run_llm_agent",
                        lambda **kw: real(**{**kw, "client": NS(chat=NS(completions=NS(create=create)))}))
    assert main(["--planner", "deepseek", "--out", str(tmp_path)]) == 2
    report = (tmp_path / "recon_report.md").read_text()
    assert "Data incomplete" in report and "collected 1 unique rows, the portal shows 15" in report
    assert not (tmp_path / "draft_emails" / "payflow_settlement_query.txt").exists()
