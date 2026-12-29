"""Offline tests: synthetic camera clips + saved frame readings. No API key needed (ffmpeg is)."""
from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ppe_agent.report import write_reports  # noqa: E402
from ppe_agent.safety import (CLEAR, COACHING, INCIDENT, check_clip, hivis_fraction, load_rules, score,  # noqa: E402
                              track)
from ppe_agent.schemas import FrameReading  # noqa: E402
from ppe_agent.video import probe  # noqa: E402
from ppe_agent.vision import MockVision  # noqa: E402

S = ROOT / "samples"
RULES = load_rules(ROOT / "rules" / "site_rules.json")
CLIPS = ["dock_cam_A", "dock_cam_B", "dock_cam_C"]

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")


@pytest.fixture(scope="session", autouse=True)
def sample_data():
    if not (S / "clips" / "dock_cam_C.mp4").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_clips.py")], check=True)


@pytest.fixture(scope="session")
def results(tmp_path_factory):
    work = tmp_path_factory.mktemp("frames")
    v = MockVision(S / "mock_readings.json")
    return [check_clip(c, S / "clips" / f"{c}.mp4", v, RULES, work) for c in CLIPS]


def test_matches_truth(results):
    assert score(results, S / "ground_truth.json") == {"verdict_accuracy": 1.0, "incident_recall": 1.0,
                                                       "false_incidents": 0, "missed_high_severity": []}
    assert [r.verdict for r in results] == [COACHING, INCIDENT, CLEAR]


def test_frames_are_exact_seconds(results):
    assert [t for t, _ in results[0].frames] == [float(s) for s in range(20)]
    assert probe(S / "clips" / "dock_cam_A.mp4").fps == 5


def test_one_misread_frame_is_not_a_breach(results):
    c = results[2]
    assert c.incidents == []
    assert any("lasted one frame" in n for n in c.notes)
    assert any("pixels show hi-vis" in n for n in c.notes)


def test_hivis_pixels_agree_with_the_scene(results):
    truth = json.loads((S / "scene_truth.json").read_text())
    frames = dict(results[0].frames)
    for p in truth["dock_cam_A"]["8"]["people"]:
        frac = hivis_fraction(frames[8.0], p["box"], RULES["hivis_rgb"], RULES["hivis_tolerance"])
        assert (frac > 0.4) if p["vest"] else (frac < 0.05)


def test_lane_needs_a_forklift(results):
    # camera C: a worker crosses the lane with no forklift around: not a breach
    assert not any(i.code == "PEDESTRIAN_IN_FORKLIFT_LANE" for i in results[2].incidents)
    high = [i for i in results[1].incidents if i.severity == "high"]
    assert len(high) == 1 and (high[0].start_s, high[0].end_s) == (7.0, 9.0)


def test_tracking_keeps_numbers_stable():
    a = FrameReading.model_validate({"people": [{"box": [100, 100, 200, 140], "vest": True, "hard_hat": True},
                                                {"box": [700, 800, 800, 840], "vest": True, "hard_hat": True}]})
    b = FrameReading.model_validate({"people": [{"box": [710, 790, 810, 830], "vest": True, "hard_hat": True},
                                                {"box": [110, 120, 210, 160], "vest": True, "hard_hat": True}]})
    t = track({0.0: a, 1.0: b}, 160)
    assert [tid for tid, _ in t[1.0]] == [2, 1]


def test_reports_hide_heads(results, tmp_path):
    paths = write_reports(results, tmp_path)
    rows = list(csv.DictReader(paths["log"].open()))
    assert {r["code"] for r in rows} == {"NO_HIVIS", "NO_HARD_HAT", "PEDESTRIAN_IN_FORKLIFT_LANE"}
    snap = tmp_path / "snapshots" / rows[0]["snapshot"]
    assert snap.exists() and "pixelated" in paths["report"].read_text()


def test_deepseek_request_shape(monkeypatch, results):
    from openai import OpenAI
    try:  # newer openai SDKs ship their HTTP layer as httpx2
        import httpx2 as httpx
    except ImportError:
        import httpx

    from ppe_agent.vision import ChatVision, default_live_vision

    seen = {}
    fixture = json.loads((S / "mock_readings.json").read_text())["dock_cam_B"]["8"]

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": json.dumps(fixture)}}],
            "usage": {"prompt_tokens": 900, "completion_tokens": 120, "total_tokens": 1020}})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    v = default_live_vision()
    assert isinstance(v, ChatVision) and v.model == "deepseek-flash"
    v.llm.client = OpenAI(base_url="https://example.invalid/v1", api_key="test",
                          http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    call = v.read_frame("dock_cam_B", 8.0, dict(results[1].frames)[8.0])
    body = seen["body"]
    assert body["response_format"] == {"type": "json_object"} and body["thinking"] == {"type": "disabled"}
    assert body["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert "do not identify anyone" in body["messages"][0]["content"]
    assert call.reading.forklift is not None
    assert call.cost_usd == pytest.approx((900 * 0.30 + 120 * 1.20) / 1e6)
