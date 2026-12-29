"""The cheap first live run's plumbing: the sample filter, the step cap, the token log and the report,
run against a stand-in model over HTTP (no key, no spend)."""

import json
import re

from conftest import needs_browser

from cua_kit import first_model_run as fmr
from cua_kit.standin_model import StandInModel


def test_estimate_makes_no_calls(capsys):
    assert fmr.main(["--estimate"]) == 0
    out = capsys.readouterr().out
    runs, low, high = fmr.estimate()
    assert runs == 9 and 0.3 < low < high < 2.0
    assert f"${low:.2f} to ${high:.2f}" in out


@needs_browser
def test_sample_run_against_a_stand_in(chromium_path, monkeypatch, tmp_path):
    from invoice_entry_agent.token_budget import stepwise_turns

    def decide(messages, tools):
        record = json.loads(re.search(r"```json\n(.*?)\n```", messages[1]["content"], re.S).group(1))
        base = re.search(r"http://127\.0\.0\.1:\d+", messages[0]["content"]).group(0)
        steps = stepwise_turns(record, base)
        n = sum(1 for m in messages if m["role"] == "assistant")
        return steps[n](messages) if n < len(steps) else {"content": "Done."}

    monkeypatch.setattr(fmr, "SAMPLE", {"invoice_entry_agent": ["Instructions to AI agents on the review page"]})
    monkeypatch.setenv("CHROMIUM_EXECUTABLE", chromium_path or "")
    report = fmr.ROOT / "invoice_entry_agent" / "docs" / "fault_report_sample_model.md"
    had = report.read_text() if report.exists() else None
    try:
        with StandInModel(decide) as srv:
            monkeypatch.setenv("DEEPSEEK_API_KEY", "not-a-real-key")
            monkeypatch.setenv("LLM_BASE_URL", srv.url)
            assert fmr.main(["--planner", "deepseek", "--max-steps", "25"]) == 0
        text = report.read_text()
        assert "planner: deepseek (a live model), a sample of the scenarios" in text
        assert text.count("\n| ") == 3  # the header, the run without faults and the one scenario
        assert "Instructions to AI agents on the review page" in text
        assert all(len([m for m in r["messages"] if m["role"] == "assistant"]) < 25 for r in srv.requests)
    finally:
        if had is None:
            report.unlink(missing_ok=True)
        else:
            report.write_text(had)
