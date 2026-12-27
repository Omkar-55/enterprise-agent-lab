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


def _fake_chat_client(seen: dict, content: str, usage: dict):
    """A real OpenAI SDK client whose HTTP layer is mocked, so the actual request body is checked."""
    from openai import OpenAI
    try:  # newer openai SDKs ship their HTTP layer as httpx2
        import httpx2 as httpx
    except ImportError:
        import httpx

    def handler(request):
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
            "usage": usage,
        })

    return OpenAI(base_url="https://example.invalid/v1", api_key="test",
                  http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_deepseek_frames_request(monkeypatch):
    """Default live path: DeepSeek Flash, key frames as images, JSON object mode, thinking off."""
    from sop_agent.analyzers import ChatVideoAnalyzer, default_live_analyzer
    from sop_agent.video import probe

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    an = default_live_analyzer()
    assert isinstance(an, ChatVideoAnalyzer) and an.name == "deepseek" and an.mode == "frames"
    seen: dict = {}
    fixture = (ROOT / "samples" / "invoice_approval.mock.json").read_text()
    an.llm.client = _fake_chat_client(seen, fixture, {
        "prompt_tokens": 20000, "completion_tokens": 700, "total_tokens": 20700,
        "prompt_cache_hit_tokens": 0, "prompt_cache_miss_tokens": 20000})
    res = an.analyze(probe(VIDEO))
    body = seen["body"]
    assert body["model"] == "deepseek-flash"
    assert body["response_format"] == {"type": "json_object"}
    assert body["thinking"] == {"type": "disabled"}
    assert "JSON schema" in body["messages"][0]["content"]
    parts = body["messages"][1]["content"]
    images = [p for p in parts if p["type"] == "image_url"]
    stamps = [p["text"] for p in parts if p["type"] == "text" and p["text"].startswith("Frame at")]
    assert 5 <= len(images) <= 25 and len(images) == len(stamps)
    assert images[0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert stamps[0] == "Frame at 00:00"
    assert res.cost_usd == pytest.approx((20000 * 0.30 + 700 * 1.20) / 1e6)
    assert len(res.draft.steps) == 6


def test_openrouter_native_video_request(monkeypatch):
    """Alternative: a video-capable Gemini model on OpenRouter gets the (shrunk) video itself."""
    from sop_agent.analyzers import ChatVideoAnalyzer
    from sop_agent.video import probe

    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    an = ChatVideoAnalyzer("openrouter", model="google/gemini-3.5-flash", max_upload_mb=0.01)
    assert an.mode == "native"
    seen: dict = {}
    fixture = (ROOT / "samples" / "invoice_approval.mock.json").read_text()
    an.llm.client = _fake_chat_client(seen, fixture, {
        "prompt_tokens": 2600, "completion_tokens": 650, "total_tokens": 3250, "cost": 0.0098})
    res = an.analyze(probe(VIDEO))
    body = seen["body"]
    assert body["messages"][1]["content"][0]["type"] == "video_url"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["usage"] == {"include": True}
    assert res.cost_usd == 0.0098 and any("shrunk" in n for n in res.notes)


def test_keyframes_drop_static_frames(tmp_path):
    from sop_agent.video import sample_keyframes

    frames = sample_keyframes(VIDEO, tmp_path, every_s=1, max_frames=60)
    assert 5 <= len(frames) < 25  # 25 sampled, static seconds dropped
    capped = sample_keyframes(VIDEO, tmp_path / "c", every_s=1, max_frames=6)
    assert len(capped) == 6 and capped[0][0] == 0
