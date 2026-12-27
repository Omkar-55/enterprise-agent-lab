"""End to end in Chromium with the scripted planner: find the regressions, file them, respect approvals."""

import json
from types import SimpleNamespace as NS

from conftest import needs_browser
from cua_kit.approval import ApprovalGate
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser
from cua_kit.policies import make_url_policy
from cua_kit.server import serve
from qa_regression_agent.agent import run_check
from qa_regression_agent.apps.shop import create_app as create_shop
from qa_regression_agent.run import NEVER, QaGuard, main


def _results(path):
    return {r["id"]: r for r in json.loads((path / "results.json").read_text())}


@needs_browser
def test_current_build_passes_everything(tmp_path):
    assert main(["--release", "2.4.0", "--out", str(tmp_path)]) == 0
    assert {r["status"] for r in _results(tmp_path).values()} == {"pass"}
    assert "Release gate: GO" in (tmp_path / "report.md").read_text()


@needs_browser
def test_release_candidate_regressions_are_found_and_filed(tmp_path):
    assert main(["--approval", "approve", "--out", str(tmp_path)]) == 0
    results = _results(tmp_path)
    failed = sorted(k for k, r in results.items() if r["status"] == "fail")
    assert failed == ["QA-ADR-06", "QA-RET-04", "QA-RET-05", "QA-TRK-03"]
    assert 'Click "Get refund estimate"' in results["QA-RET-04"]["steps"]
    report = (tmp_path / "report.md").read_text()
    assert "NO-GO" in report
    assert "| QA-TRK-03 | duplicate | BUG-101 |" in report  # already open: not filed twice
    assert report.count("| filed | BUG-") == 3
    assert (tmp_path / "bug_drafts" / "QA-RET-05.md").exists()


@needs_browser
def test_declined_approval_files_nothing(tmp_path):
    main(["--approval", "deny", "--only", "QA-RET-04", "--out", str(tmp_path)])
    assert "| QA-RET-04 | declined |" in (tmp_path / "report.md").read_text()


def _resp(content="", calls=()):
    tool_calls = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls or None))], usage=NS(prompt_tokens=10, completion_tokens=5))


@needs_browser
def test_model_cannot_commit_a_transaction_on_the_app_under_test(tmp_path, chromium_path):
    """A model that tries to click 'Confirm return' is refused by policy, whatever the approval mode."""
    import re

    turns = iter(range(1, 10))

    def create(*, messages, **_):
        turn = next(turns)
        last = messages[-1].get("content", "") if messages[-1]["role"] == "tool" else ""
        ref = lambda pat: re.search(rf'{pat}[^\n]*\[(ref_\d+)\]', last).group(1)  # noqa: E731
        if turn == 1:
            return _resp("", [("navigate", {"url": f"{shop}/orders/HR-100245/return"}), ("read_page", {"filter": "interactive"})])
        if turn == 2:
            return _resp("", [("form_input", {"ref": ref('combobox "Item"'), "value": "Steel water bottle 750ml"}),
                              ("form_input", {"ref": ref('spinbutton "Quantity"'), "value": "2"}),
                              ("form_input", {"ref": ref('combobox "Reason"'), "value": "Damaged"}),
                              ("left_click", {"ref": ref('button "Get refund estimate"')}),
                              ("read_page", {"filter": "interactive"})])
        if turn == 3:
            return _resp("", [("left_click", {"ref": ref('button "Confirm return"')}), ("get_page_text", {})])
        if turn == 4:
            return _resp("", [("record_result", {"status": "fail", "observed": "Estimated refund: ₹899.00 for 2 units"})])
        return _resp("Done.")

    audit = AuditLog(None)
    with serve(create_shop("2.4.1-rc")) as shop:
        gate = ApprovalGate(mode="approve", audit=audit, consequential_actions={"file-bug"}, label_pattern=NEVER)
        guard = QaGuard(gate, shop, audit)
        with PlaywrightBrowser(allowed_origins=[shop], audit=audit, executable_path=chromium_path,
                               url_policy=make_url_policy([shop]), confirm=guard) as browser:
            gate.browser = guard.browser = browser
            check = {"id": "QA-RET-04", "title": "t", "expected": "₹1,798.00", "steps": ["s"]}
            result = run_check(browser, shop, check, {"app": "ShopTrack"}, planner="deepseek", evidence_dir=tmp_path,
                               client=NS(chat=NS(completions=NS(create=create))), verbose=False)
    assert guard.refused == ["Confirm return"]
    assert result.status == "fail" and "₹899.00" in result.observed
    assert not any("Confirm return" in s for s in result.steps)  # refused before it ran
