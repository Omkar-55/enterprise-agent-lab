"""End-to-end: real Chromium, the real portal, the SDK toolset pipeline, scripted planner (no API key)."""

from pathlib import Path

from conftest import needs_browser
from cua_kit.approval import ApprovalGate
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser
from cua_kit.policies import make_url_policy
from cua_kit.server import serve
from invoice_entry_agent.agent import key_scripted, portal_record, review_packet
from invoice_entry_agent.extract import extract_offline, validate
from invoice_entry_agent.portal.app import create_app
from invoice_entry_agent.run import main, portal_session_cookie

SAMPLES = Path(__file__).parents[1] / "sample_invoices"


def _run(mode, invoice_file, chromium_path):
    app = create_app()
    with serve(app) as base:
        gate = ApprovalGate(mode=mode, consequential_actions={"submit-payment"}, guarded_paths=("/invoices/review/",))
        with PlaywrightBrowser(
            allowed_origins=[base],
            cookies=portal_session_cookie(base, "apclerk", "demo-only-password"),
            executable_path=chromium_path,
            url_policy=make_url_policy([base]),
            confirm=gate,
            audit=AuditLog(None),
        ) as browser:
            gate.browser = browser
            checked = validate(extract_offline(SAMPLES / invoice_file))
            gate.review = review_packet(portal_record(checked))
            outcome = key_scripted(browser, base, checked)
    return outcome, app.state.store["posted"], gate


@needs_browser
def test_posts_invoice_after_approval(chromium_path):
    outcome, posted, gate = _run("approve", "01_brightline_INV-BP-4471.pdf", chromium_path)
    assert outcome.status == "posted" and outcome.document_number == "AP-26-000118"
    entry = posted[-1]
    assert entry["invoice_number"] == "INV-BP-4471" and entry["total"] == 93692.00 and entry["invoice_date"] == "18/12/2026"
    assert [d["decision"] for d in gate.decisions] == ["approved"]


@needs_browser
def test_declined_approval_means_nothing_is_posted(chromium_path):
    outcome, posted, gate = _run("deny", "02_coastal_CCL-0932.pdf", chromium_path)
    assert outcome.status == "declined_by_approver"
    assert [p["invoice_number"] for p in posted] == ["INV-BP-4380"]  # only the seed entry


@needs_browser
def test_duplicate_is_reported_not_worked_around(chromium_path):
    outcome, posted, gate = _run("approve", "03_brightline_INV-BP-4380_resent.pdf", chromium_path)
    assert outcome.status == "rejected_by_portal" and "E201" in outcome.notes
    assert gate.decisions == []  # never reached the submit button


@needs_browser
def test_full_batch_cli(tmp_path, chromium_path):
    assert main(["--approval", "approve", "--out", str(tmp_path)]) == 0
    report = (tmp_path / "report.md").read_text()
    assert "| Posted | 2 |" in report and "MOS-11902" in report
    assert (tmp_path / "audit.jsonl").read_text().count('"kind": "approval"') == 2


@needs_browser
def test_session_lost_at_submit_is_checked_not_rekeyed(tmp_path, monkeypatch):
    """The session runs out just as Submit for payment is pressed. The harness signs in again and the agent looks the
    invoice up in the register instead of keying it again, so it is posted once, not twice."""
    import json

    from invoice_entry_agent.run import main

    monkeypatch.setenv("CUA_FAULTS", json.dumps([{"kind": "timeout", "after": 4, "times": 1}]))
    main(["--approval", "approve", "--out", str(tmp_path)])
    outcomes = {o["invoice_number"]: o for o in json.loads((tmp_path / "outcomes.json").read_text())}
    first = outcomes["INV-BP-4471"]
    assert first["status"] == "posted" and "confirmed in the register" in first["notes"]
    assert outcomes["CCL/26-27/0932"]["status"] == "posted"
