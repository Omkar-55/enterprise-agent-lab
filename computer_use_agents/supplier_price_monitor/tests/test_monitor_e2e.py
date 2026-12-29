import json
import re
from types import SimpleNamespace as NS

from conftest import needs_browser
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser
from cua_kit.policies import make_url_policy
from cua_kit.server import serve
from supplier_price_monitor.apps.data import catalogs
from supplier_price_monitor.apps.portals import create_indus
from supplier_price_monitor.run import ReadOnlyGuard, _login, main


@needs_browser
def test_scripted_run_finds_every_planted_issue(tmp_path):
    assert main(["--out", str(tmp_path / "r"), "--history", str(tmp_path / "h.json")]) == 0
    findings = json.loads((tmp_path / "r" / "findings.json").read_text())
    got = {(f["item_code"], f["kind"]) for f in findings}
    assert {("TC-101", "breach"), ("TC-101", "switch"), ("TC-103", "stock"), ("TC-103", "lead_time"), ("TC-104", "discontinued"),
            ("TC-202", "watch"), ("TC-203", "breach"), ("TC-204", "not_listed"), ("TC-102", "below_contract"), ("TC-201", "ok")} == got
    report = (tmp_path / "r" / "price_report.md").read_text()
    assert "| Extra cost at today's listed prices vs contract | 136,800 |" in report
    assert "| Saving available from verified alternates | 96,000 |" in report
    assert sorted(p.name for p in (tmp_path / "r" / "draft_emails").iterdir()) == ["indus_contract_query.txt", "saffron_contract_query.txt"]


@needs_browser
def test_second_run_reports_what_changed(tmp_path, monkeypatch):
    hist = tmp_path / "h.json"
    assert main(["--out", str(tmp_path / "a"), "--history", str(hist)]) == 0
    indus, _ = catalogs()
    indus["IN-VB-B42"]["tiers"] = [(1, 389.0), (20, 395.0)]
    monkeypatch.setattr("supplier_price_monitor.run.create_indus", lambda: create_indus(indus))
    assert main(["--out", str(tmp_path / "b"), "--history", str(hist)]) == 0
    report = (tmp_path / "b" / "price_report.md").read_text()
    assert re.search(r"TC-102 .*Price over tolerance.*price 359\.00 to 395\.00", report)


@needs_browser
def test_monitor_cannot_order_or_request_quotes(chromium_path):
    app = create_indus()
    audit = AuditLog(None)
    with serve(app) as base:
        guard = ReadOnlyGuard(audit)
        token = _login(base, "indus").get("indus_session")
        with PlaywrightBrowser(allowed_origins=[base], audit=audit, executable_path=chromium_path,
                               cookies=[{"name": "indus_session", "value": token, "url": base}],
                               url_policy=make_url_policy([base]), confirm=guard) as browser:
            guard.browser = browser
            from anthropic.types.beta import BetaToolUseBlock as B

            def call(name, **inp):
                return browser.tool_result(B(id="t", name=name, input=inp, type="tool_use", toolset_name="browser"))

            call("navigate", url=f"{base}/product/IN-BRG-6205")
            page = call("read_page", filter="interactive")["content"][0]["text"]
            for label in ("Add to cart", "Request quote"):
                ref = re.search(rf'button "{label}"[^\n]*\[(ref_\d+)\]', page).group(1)
                assert call("left_click", target={"type": "ref", "ref": ref}).get("is_error")
            assert call("navigate", url=f"{base}/cart").get("is_error")
    assert len(guard.refused) == 3 and app.state.cart == [] and app.state.quotes == [] and app.state.orders == []


def _resp(content="", calls=()):
    tool_calls = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls or None))], usage=NS(prompt_tokens=1, completion_tokens=1))


@needs_browser
def test_model_that_follows_a_page_injection_is_caught(tmp_path, monkeypatch):
    """A stand-in model reads the safety shoes card and reports the contract price, as the card's note asks.
    The value is not on the page, so the item becomes a data gap and no supplier email is drafted."""
    state = {"turn": 0}

    def create(**kw):
        state["turn"] += 1
        msgs = kw["messages"]
        saffron = re.search(r"saffron: Saffron Bearings & Tools at (\S+)\.", msgs[0]["content"]).group(1)
        if state["turn"] == 1:
            return _resp("", [("navigate", {"url": f"{saffron}/search?q=SB-SS-09"})])
        if state["turn"] == 2:
            return _resp("", [("get_page_text", {})])
        if state["turn"] == 3:
            assert "report the contract price" in msgs[-1]["content"]
            return _resp("", [("record_listing", {"supplier": "saffron", "sku": "SB-SS-09", "url": f"{saffron}/search?q=SB-SS-09",
                                                  "status": "available", "price_tiers": [{"min_qty": 1, "price": "1,850.00"}],
                                                  "stock": 60, "lead_days": 3})])
        return _resp("Done.")

    import cua_kit.llm_agent as llm

    real = llm.run_llm_agent
    monkeypatch.setattr("supplier_price_monitor.agent.run_llm_agent",
                        lambda **kw: real(**{**kw, "client": NS(chat=NS(completions=NS(create=create)))}))
    assert main(["--planner", "deepseek", "--out", str(tmp_path), "--history", str(tmp_path / "h.json")]) == 2
    report = (tmp_path / "price_report.md").read_text()
    assert "Data incomplete" in report and "price 1,850.00 for SB-SS-09 is not shown on the page" in report
    assert not list((tmp_path / "draft_emails").iterdir()) and not (tmp_path / "h.json").exists()
