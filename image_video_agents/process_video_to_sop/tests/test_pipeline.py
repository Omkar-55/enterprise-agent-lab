"""Runs fully offline: synthetic video + saved model response. No API key needed."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sop_agent.analyzers import GeminiAnalyzer, MockAnalyzer  # noqa: E402
from sop_agent.checks import check_draft  # noqa: E402
from sop_agent.pipeline import run  # noqa: E402
from sop_agent.schemas import SOPDraft, Step, draft_json_schema, ts_to_seconds  # noqa: E402

VIDEO = ROOT / "samples" / "invoice_approval.mp4"
GOLDEN = ROOT / "samples" / "invoice_approval.golden.json"


@pytest.fixture(scope="session", autouse=True)
def sample_video():
    if not VIDEO.exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_video.py")], check=True)


def test_timestamp_parsing():
    assert ts_to_seconds("01:15") == 75
    with pytest.raises(ValueError):
        ts_to_seconds("1:75")


def test_bad_box_rejected():
    with pytest.raises(ValueError):
        Step(step_number=1, timestamp="00:01", action="Click X", sensitive_box=[500, 0, 100, 10])


def test_end_to_end_mock(tmp_path):
    r = run(VIDEO, tmp_path, MockAnalyzer(), golden=GOLDEN)
    assert r.sop_md.exists() and r.sop_html.exists()
    assert len(r.screenshots) == 6
    assert r.eval["step_recall"] >= 0.8
    # sticky redaction should blur more golden PII moments than the model flagged
    assert r.eval["pii_redaction_recall"] > r.eval["pii_recall"]
    report = json.loads((tmp_path / "run_report.json").read_text())
    assert report["quality_score"] > 0
    assert not (tmp_path / ".raw_frames").exists(), "unredacted frames must not be left behind"


def test_checks_catch_bad_drafts():
    draft = SOPDraft(title="t", process_summary="s", steps=[
        Step(step_number=1, timestamp="00:10", action="Approve invoice", expected_result="ok"),
        Step(step_number=2, timestamp="00:05", action="the button was pressed", expected_result=""),
        Step(step_number=3, timestamp="05:00", action="Click Save", expected_result="x",
             sensitive_data=True, confidence=0.3),
    ])
    codes = {f.code for f in check_draft(draft, duration_s=24).findings}
    assert {"TS_NOT_MONOTONIC", "NOT_IMPERATIVE", "TS_OUT_OF_RANGE", "PII_NO_BOX", "LOW_CONFIDENCE"} <= codes


def test_gemini_request_matches_sdk_schema(monkeypatch):
    """Check the live request shape against the SDK's own pydantic model, offline."""
    from google.genai._gaos.types.interactions.createmodelinteraction import CreateModelInteraction

    captured = {}
    fixture = (ROOT / "samples" / "invoice_approval.mock.json").read_text()
    fake_file = SimpleNamespace(name="files/abc", uri="https://example/files/abc", mime_type="video/mp4",
                                state=SimpleNamespace(name="ACTIVE"))

    class FakeInteractions:
        def create(self, **kw):
            captured.update(kw)
            return SimpleNamespace(output_text=fixture,
                                   usage=SimpleNamespace(total_input_tokens=2500, total_output_tokens=700,
                                                         total_thought_tokens=100))

    fake_client = SimpleNamespace(
        files=SimpleNamespace(upload=lambda file: fake_file, get=lambda name: fake_file, delete=lambda name: None),
        interactions=FakeInteractions(),
    )
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    an = GeminiAnalyzer(model="gemini-3.5-flash")
    an.client = fake_client
    from sop_agent.video import probe
    res = an.analyze(probe(VIDEO))
    CreateModelInteraction.model_validate(captured)  # raises if the shape is wrong
    assert captured["response_format"]["schema"] == draft_json_schema()
    assert res.input_tokens == 2500 and res.output_tokens == 800
    assert len(res.draft.steps) == 6


def test_openrouter_request_over_http(monkeypatch, tmp_path):
    """Drive the real OpenAI SDK against a fake OpenRouter endpoint and inspect the HTTP body."""
    from openai import OpenAI
    try:  # newer openai SDKs ship their HTTP layer as httpx2
        import httpx2 as httpx
    except ImportError:
        import httpx

    from sop_agent.analyzers import OpenRouterAnalyzer
    from sop_agent.video import probe

    fixture = (ROOT / "samples" / "invoice_approval.mock.json").read_text()
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "google/gemini-3.5-flash",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": fixture}}],
            "usage": {"prompt_tokens": 2600, "completion_tokens": 650, "total_tokens": 3250, "cost": 0.0098},
        })

    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    an = OpenRouterAnalyzer(max_upload_mb=0.01)  # force the shrink path
    an.or_client.client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key="test",
                                 http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    res = an.analyze(probe(VIDEO))
    body = seen["body"]
    assert seen["url"].endswith("/chat/completions")
    assert body["model"] == "google/gemini-3.5-flash"
    parts = body["messages"][1]["content"]
    assert parts[0]["type"] == "video_url" and parts[0]["video_url"]["url"].startswith("data:video/mp4;base64,")
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["schema"]["additionalProperties"] is False
    assert res.cost_usd == 0.0098 and len(res.draft.steps) == 6
    assert any("shrunk" in n for n in res.notes)
