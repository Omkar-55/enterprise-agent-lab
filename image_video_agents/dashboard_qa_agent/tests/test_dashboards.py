"""Offline tests: synthetic dashboard screenshots + source data + saved readings. No API key needed."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dash_agent.pixels import bar_heights, height_outliers  # noqa: E402
from dash_agent.qa import (BLOCK, FIX, SEND, check, load_dashboards, load_rules, load_source,  # noqa: E402
                           parse_number, qa_batch, score)
from dash_agent.report import write_reports  # noqa: E402
from dash_agent.schemas import DashboardReading  # noqa: E402
from dash_agent.vision import MockVision  # noqa: E402

S = ROOT / "samples"
RULES = load_rules(ROOT / "rules" / "qa_rules.json")


@pytest.fixture(scope="session", autouse=True)
def sample_data():
    if not (S / "screens" / "DSH-06.png").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_dashboards.py")], check=True)


@pytest.fixture(scope="session")
def results():
    return qa_batch(load_dashboards(S / "dashboards.csv"), S / "screens", S, MockVision(S / "mock_readings.json"), RULES)


def test_routes_match_truth(results):
    assert score(results, S / "ground_truth.json") == {"route_accuracy": 1.0, "finding_recall": 1.0,
                                                       "wrong_numbers_sent": []}


def test_parse_number():
    assert parse_number("₹ 4.82 Cr") == 4.82
    assert parse_number("61,240") == 61240
    assert parse_number("6.1%") == 6.1
    assert parse_number("n/a") is None


def test_bars_measured_from_pixels():
    h = [x for _, x in bar_heights(S / "screens" / "DSH-01.png", (37, 99, 235))]
    assert len(h) == 4 and h[1] > h[0] > h[3] > h[2]  # South > North > West > East
    assert len(bar_heights(S / "screens" / "DSH-05.png", (37, 99, 235))) == 3


def test_height_outlier_is_the_wrong_bar_only():
    assert height_outliers([1.32, 1.41, 0.92, 1.17], [184, 282, 184, 234], 0.0, 8) == [(0, -30.3)]
    assert height_outliers([1.32, 1.41, 0.92, 1.17], [264, 282, 184, 234], 0.0, 8) == []


def test_stale_refresh_is_explained(results):
    r = next(r for r in results if r.dash.dashboard_id == "DSH-02")
    assert r.findings[0].code == "STALE_PERIOD"
    assert all("last period" in f.message for f in r.findings if f.code == "KPI_MISMATCH")


def test_truncated_axis_is_fix_not_block(results):
    r = next(r for r in results if r.dash.dashboard_id == "DSH-03")
    assert r.route == FIX and [f.code for f in r.findings] == ["AXIS_TRUNCATED"]


def test_tile_and_chart_must_agree():
    reading = DashboardReading.model_validate(json.loads((S / "mock_readings.json").read_text())["DSH-01.png"])
    reading.kpis[0].value_text = "₹ 5.10 Cr"
    d = load_dashboards(S / "dashboards.csv")[0]
    f = check(d, reading, load_source(S / d.source), [], RULES, None)
    assert {"KPI_MISMATCH", "TILE_CHART_DISAGREE"} <= {x.code for x in f}


def test_reports(results, tmp_path):
    paths = write_reports(results, S / "screens", tmp_path)
    rows = list(csv.DictReader(paths["qa"].open()))
    assert {r["route"] for r in rows} == {SEND, FIX, BLOCK}
    assert "## DSH-04 · BLOCK" in paths["notes"].read_text() and paths["sheet"].exists()


def test_deepseek_request_shape(monkeypatch):
    from openai import OpenAI
    try:  # newer openai SDKs ship their HTTP layer as httpx2
        import httpx2 as httpx
    except ImportError:
        import httpx

    from dash_agent.vision import ChatVision, default_live_vision

    seen = {}
    fixture = json.loads((S / "mock_readings.json").read_text())["DSH-06.png"]

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": json.dumps(fixture)}}],
            "usage": {"prompt_tokens": 1250, "completion_tokens": 320, "total_tokens": 1570}})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    v = default_live_vision()
    assert isinstance(v, ChatVision) and v.model == "deepseek-flash"
    v.llm.client = OpenAI(base_url="https://example.invalid/v1", api_key="test",
                          http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    call = v.assess(S / "screens" / "DSH-06.png", "Dashboard DSH-06.")
    body = seen["body"]
    assert body["response_format"] == {"type": "json_object"} and body["thinking"] == {"type": "disabled"}
    assert body["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert "round, convert or fix" in body["messages"][0]["content"]
    assert call.assessment.kpis[2].value_text == "0.6%"
    assert call.cost_usd == pytest.approx((1250 * 0.30 + 320 * 1.20) / 1e6)
