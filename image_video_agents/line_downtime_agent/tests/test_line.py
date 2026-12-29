"""Offline tests: synthetic line clips + saved stop readings. No API key needed (ffmpeg is)."""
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

from line_agent.analysis import check_clip, load_rules, oee, score, Stop  # noqa: E402
from line_agent.report import write_reports  # noqa: E402
from line_agent.signals import belt_shift  # noqa: E402
from line_agent.vision import MockVision  # noqa: E402

S = ROOT / "samples"
RULES = load_rules(ROOT / "rules" / "line_rules.json")
CLIPS = ["line3_cam_A", "line3_cam_B", "line3_cam_C"]

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")


@pytest.fixture(scope="session", autouse=True)
def sample_data():
    if not (S / "clips" / "line3_cam_C.mp4").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_clips.py")], check=True)


@pytest.fixture(scope="session")
def results(tmp_path_factory):
    work = tmp_path_factory.mktemp("frames")
    v = MockVision(S / "mock_readings.json")
    return [check_clip(c, S / "clips" / f"{c}.mp4", v, RULES, work) for c in CLIPS]


def test_matches_ground_truth(results):
    assert score(results, S / "ground_truth.json") == {
        "unit_count_error": 0, "stops_found": "5/5", "cause_correct": "5/5", "false_stops": 0}


def test_causes_and_review_status(results):
    a, b, c = results
    assert [s.cause for s in a.stops] == ["jam", "starved"]
    assert [s.cause for s in b.stops] == ["breakdown", "planned_stop"] and b.stops[1].planned
    assert b.stops[0].fault_code == "E-114" and b.stops[0].status == "confirmed"
    # The saved reading for C deliberately calls the short stop a jam; the pixels saw a stopped belt.
    assert c.stops[0].cause == "short_stop" and c.stops[0].status == "needs review"


def test_oee_excludes_planned_stops(results):
    b = results[1].oee
    assert b["planned_stop_s"] == 13.0 and b["planned_production_s"] == 47.0
    assert b["availability"] == pytest.approx(34 / 47, abs=1e-3)
    o = oee(60, [0.0] * 10, [Stop(10, 20, "jam", {})], RULES)
    assert o["availability"] == pytest.approx(50 / 60, abs=1e-3) and o["performance"] == pytest.approx(30 / 50, abs=1e-3)


def test_slow_running_found(results):
    assert results[2].slow and results[2].slow[0][2] == pytest.approx(0.7, abs=0.05)


def test_belt_shift():
    import numpy as np
    base = np.tile(np.r_[np.zeros(20), np.ones(20) * 30], 30)
    assert belt_shift(base, np.roll(base, 8)) == 8 and belt_shift(base, base) == 0


def test_reports(results, tmp_path):
    paths = write_reports(results, tmp_path, RULES)
    assert paths["timeline"].exists() and (tmp_path / "line3_cam_A_stops.png").exists()
    rows = list(csv.DictReader(open(tmp_path / "stops.csv")))
    assert len(rows) == 5
    tickets = json.loads((tmp_path / "maintenance_tickets.json").read_text())
    assert len(tickets) == 1 and tickets[0]["route_to"] == "Maintenance (electrical)" and "not sent" in tickets[0]["status"]
    md = (tmp_path / "report.md").read_text()
    assert "needs review" in md and "70% of rated belt speed" in md


def test_unknown_fault_code_flagged(results):
    from line_agent.analysis import reconcile
    from line_agent.schemas import StopReading
    s = Stop(10, 20, "breakdown", {})
    reconcile(s, StopReading(cause="breakdown", fault_code="E-999"), RULES)
    assert not s.fault_code and any("E-999" in n for n in s.notes)


def test_live_request_shape(monkeypatch, results):
    try:  # newer openai SDKs ship their HTTP layer as httpx2
        import httpx2 as httpx
    except ImportError:
        import httpx
    from openai import OpenAI
    from line_agent.vision import ChatVision, default_live_vision

    seen = {}
    fixture = json.loads((S / "mock_readings.json").read_text())["line3_cam_B"]["15"]

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": json.dumps(fixture)}}],
            "usage": {"prompt_tokens": 1900, "completion_tokens": 140, "total_tokens": 2040}})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    v = default_live_vision()
    assert isinstance(v, ChatVision) and v.model == "deepseek-flash"
    v.llm.client = OpenAI(base_url="https://example.invalid/v1", api_key="test",
                          http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    call = v.read_stop("line3_cam_B", 15.0, results[1].frames_for_review[1])
    body = seen["body"]
    assert body["response_format"] == {"type": "json_object"} and body["thinking"] == {"type": "disabled"}
    imgs = [c for c in body["messages"][1]["content"] if c["type"] == "image_url"]
    assert len(imgs) == 2 and imgs[0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert "Never describe or identify them" in body["messages"][0]["content"]
    assert call.reading.fault_code == "E-114"
    assert call.cost_usd == pytest.approx((1900 * 0.30 + 140 * 1.20) / 1e6)


def test_app_smoke():
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run()
    at.button[0].click().run()
    assert not at.exception
    assert any("needs review" in m.value for m in at.markdown)
