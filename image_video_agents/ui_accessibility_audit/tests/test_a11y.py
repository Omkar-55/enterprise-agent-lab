"""Offline tests: WCAG maths, synthetic screens + saved element lists. No API key needed."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from a11y_agent.audit import audit, score_against_truth  # noqa: E402
from a11y_agent.pixels import contrast, suggest  # noqa: E402
from a11y_agent.report import write_report  # noqa: E402
from a11y_agent.schemas import Element, ScreenReading  # noqa: E402
from a11y_agent.vision import MockVision  # noqa: E402

S = ROOT / "samples"


@pytest.fixture(scope="session", autouse=True)
def screens():
    if not (S / "signin_A.png").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_screens.py")], check=True)


def run(name):
    return audit(S / name, MockVision(S / "mock_elements.json").read(S / name).reading)


def test_wcag_contrast_reference_values():
    assert contrast((0, 0, 0), (255, 255, 255)) == pytest.approx(21.0)
    assert contrast((118, 118, 118), (255, 255, 255)) == pytest.approx(4.54, abs=0.02)  # #767676, the classic AA grey
    hx, r = suggest((175, 175, 175), (255, 255, 255), 4.5)
    assert r >= 4.5 and hx.startswith("#")


def test_findings_match_truth():
    s = score_against_truth([run("signin_A.png"), run("signin_B.png")], S / "ground_truth.json")
    assert s["precision"] == 1.0 and s["recall"] == 1.0


def test_measured_colours_are_close_to_what_was_drawn():
    r = run("signin_A.png")
    placeholder = r.measured[4]
    assert placeholder["bg"] == "#FFFFFF" and placeholder["fg"] == "#AFAFAF"  # drawn as (175,175,175)


def test_scale_changes_target_size():
    elements = [Element(id=1, kind="button", label="", box=[10, 900, 40, 950], icon_only=True)]
    at2 = audit(S / "signin_B.png", ScreenReading(elements=elements), scale=2)
    at1 = audit(S / "signin_B.png", ScreenReading(elements=elements), scale=1)
    assert "TARGET_TOO_SMALL" in {i.code for i in at2.issues}
    assert "TARGET_TOO_SMALL" not in {i.code for i in at1.issues}


def test_report(tmp_path):
    r = run("signin_A.png")
    paths = write_report(r, MockVision(S / "mock_elements.json").read(S / "signin_A.png").reading,
                         {"model": "mock", "cost_usd": 0.0}, tmp_path)
    assert paths["annotated"].exists() and "1.4.3 Contrast" in paths["markdown"].read_text()
    assert json.loads(paths["json"].read_text())["issues"][0]["wcag"]


def test_deepseek_request_shape(monkeypatch):
    from openai import OpenAI
    try:  # newer openai SDKs ship their HTTP layer as httpx2
        import httpx2 as httpx
    except ImportError:
        import httpx

    from a11y_agent.vision import ChatVision, default_live_vision

    seen = {}
    fixture = json.loads((S / "mock_elements.json").read_text())["signin_B.png"]

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(fixture)}}],
            "usage": {"prompt_tokens": 1300, "completion_tokens": 900, "total_tokens": 2200}})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    v = default_live_vision()
    assert isinstance(v, ChatVision)
    v.llm.client = OpenAI(base_url="https://example.invalid/v1", api_key="test",
                          http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    call = v.read(S / "signin_B.png")
    assert seen["body"]["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert len(call.reading.elements) == len(fixture["elements"])
