"""Offline tests: synthetic ads + scripted model answers. No API key needed."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ad_agent.report import write_report  # noqa: E402
from ad_agent.rules import aspect_label, check, load_rules, score_against_truth  # noqa: E402
from ad_agent.schemas import AdReading, FrameReading, OnScreenText  # noqa: E402
from ad_agent.video import probe  # noqa: E402
from ad_agent.vision import MockVision  # noqa: E402

RULES = load_rules(ROOT / "rules" / "fund_ad_rules.json")


@pytest.fixture(scope="session", autouse=True)
def ads():
    if not (ROOT / "samples" / "ad_A.mp4").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_ads.py")], check=True)


def run(name, channel="instagram_reels"):
    meta = probe(ROOT / "samples" / name)
    return check(meta, MockVision(ROOT / "samples" / "mock_scenes.json").read(meta, "x").reading, RULES, channel)


def test_verdicts_match_truth():
    reps = [run("ad_A.mp4"), run("ad_B.mp4")]
    assert [r.verdict for r in reps] == ["FIX_REQUIRED", "PASS"]
    s = score_against_truth(reps, ROOT / "samples" / "ground_truth.json")
    assert s["precision"] == 1.0 and s["recall"] == 1.0


def test_small_print_is_not_dropped_by_frame_sampling():
    r = run("ad_A.mp4")
    assert r.disclaimer_seconds == pytest.approx(1.5)  # the 1.5 s tiny disclaimer was seen


def test_channel_spec():
    assert aspect_label(720, 1280) == "9:16" and aspect_label(1920, 1080) == "16:9"
    assert "ASPECT_RATIO" in {i.rule for i in run("ad_B.mp4", "youtube").issues}


def _reading(texts, logo=True, t=0.0):
    return AdReading(frames=[FrameReading(t_s=t, texts=[OnScreenText(**x) for x in texts], logo_visible=logo)])


def test_claim_rules_unit():
    meta = probe(ROOT / "samples" / "ad_B.mp4")
    disc = {"text": RULES["mandatory_disclaimer"]["text"], "kind": "disclaimer", "line_height": 35}
    ok = check(meta, _reading([disc, {"text": "Assured returns of 9%*", "kind": "claim"}]), RULES, "instagram_reels")
    rules = {i.rule for i in ok.issues}
    assert "BANNED_CLAIM" in rules and "FOOTNOTE_MISSING" in rules
    price = check(meta, _reading([disc, {"text": "SIP from Rs 500/month", "kind": "claim"}]), RULES, "instagram_reels")
    assert not {"CLAIM_WITHOUT_FOOTNOTE", "BANNED_CLAIM"} & {i.rule for i in price.issues}  # a price is not a return claim
    none = check(meta, _reading([{"text": "Invest today", "kind": "headline"}], logo=False), RULES, "instagram_reels")
    assert {"DISCLAIMER_MISSING", "NO_END_CARD_LOGO"} <= {i.rule for i in none.issues}


def test_report_files(tmp_path):
    r = run("ad_A.mp4")
    paths = write_report(ROOT / "samples" / "ad_A.mp4", r,
                         {"model": "mock", "input_tokens": 1, "output_tokens": 1, "cost_usd": 0.0}, tmp_path)
    assert paths["sheet"].exists() and "FIX_REQUIRED" in paths["markdown"].read_text()
    assert json.loads(paths["json"].read_text())["verdict"] == "FIX_REQUIRED"


def test_deepseek_request_shape(monkeypatch):
    from openai import OpenAI
    try:  # newer openai SDKs ship their HTTP layer as httpx2
        import httpx2 as httpx
    except ImportError:
        import httpx

    from ad_agent.vision import ChatVision, default_live_vision

    seen = {}
    content = json.dumps({"frames": [{"t_s": 0.0, "texts": [], "logo_visible": False, "logo_box": []}],
                          "product": "fund", "confidence": 0.8})

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 10000, "completion_tokens": 900, "total_tokens": 10900}})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    v = default_live_vision()
    assert isinstance(v, ChatVision) and v.model == "deepseek-flash"
    v.llm.client = OpenAI(base_url="https://example.invalid/v1", api_key="test",
                          http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    call = v.read(probe(ROOT / "samples" / "ad_A.mp4"), "Northstar Funds")
    parts = seen["body"]["messages"][1]["content"]
    images = [p for p in parts if p["type"] == "image_url"]
    assert len(images) == call.frames_sent >= 8
    assert seen["body"]["thinking"] == {"type": "disabled"}
    assert any(p.get("text", "").startswith("Frame at 13.5s") for p in parts)
