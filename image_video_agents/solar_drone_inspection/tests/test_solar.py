"""Offline tests: synthetic thermal flights + saved readings. No API key needed (ffmpeg is)."""
from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pv_agent.inspect import inspect_flight, load_rules, score  # noqa: E402
from pv_agent.report import write_reports  # noqa: E402
from pv_agent.thermal import PaletteDecoder, ironbow, shift  # noqa: E402
from pv_agent.vision import MockVision  # noqa: E402

S = ROOT / "samples"
RULES = load_rules(ROOT / "rules" / "inspection_rules.json")
FLIGHTS = ["flight_01", "flight_02", "flight_03"]
pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")


@pytest.fixture(scope="session", autouse=True)
def sample_data():
    if not (S / "flights" / "flight_03.mp4").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_flights.py")], check=True)


@pytest.fixture(scope="session")
def results(tmp_path_factory):
    work = tmp_path_factory.mktemp("work")
    v = MockVision(S / "mock_readings.json")
    return [inspect_flight(f, S / "flights" / f"{f}.mp4", v, RULES, work) for f in FLIGHTS]


def test_matches_ground_truth(results):
    assert score(results, S / "ground_truth.json") == {"faults_found": "6/6", "type_correct": "6/6", "false_alarms": 0}


def test_every_panel_found_despite_glare_and_wobble(results):
    assert [len(r.panels) for r in results] == [72, 72, 40]


def test_findings_and_severity(results):
    a = {x.pid: x for x in results[0].anomalies}
    assert a["A07"].kind == "hot_cell" and a["A07"].severity == "urgent"
    assert a["A24"].kind == "string_offline" and a["A24"].members == ["A24", "A25"]
    assert a["B15"].kind == "bypass_diode"
    # the saved reading for flight 2 calls the diode a shadow: it goes to review
    assert {x.pid: x.status for x in results[1].anomalies}["A30"] == "needs review"


def test_low_irradiance_makes_flight_provisional(results):
    r = results[2]
    assert not r.valid and "520 W/m²" in r.warnings[0]
    assert all("Provisional" in n for a in r.anomalies for n in a.notes)


def test_palette_round_trip():
    dec = PaletteDecoder(15, 75)
    pal = ironbow().astype(np.uint8)
    temps = dec(pal[[0, 64, 128, 192, 255]][None])[0]
    assert np.allclose(temps, [15, 30.1, 45.1, 60.2, 75], atol=0.6)


def test_shift_ignores_glare():
    rng = np.random.default_rng(1)
    a = rng.normal(30, 3, (120, 200)).astype(np.float32)
    b = np.roll(a, -9, axis=1)
    b[40:70, 90:120] = 74.0   # glare in the same screen spot
    a2 = a.copy(); a2[40:70, 90:120] = 74.0
    assert shift(b, a2, near=(-10, 0)) == (-9, 0)


def test_reports(results, tmp_path):
    paths = write_reports(results, tmp_path, RULES)
    assert paths["flight_01_map"].exists() and paths["flight_01_findings"].exists()
    rows = list(csv.DictReader(open(tmp_path / "work_orders.csv")))
    assert len(rows) == 6 and all(r["status"] == "draft, not sent" for r in rows)
    assert "provisional" in (tmp_path / "report.md").read_text()


def test_live_request_shape(monkeypatch, results):
    try:
        import httpx2 as httpx
    except ImportError:
        import httpx
    from openai import OpenAI
    from pv_agent.vision import ChatVision, default_live_vision

    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant",
                         "content": json.dumps({"kind": "hot_cell", "note": "one bright cell"})}}],
            "usage": {"prompt_tokens": 800, "completion_tokens": 50, "total_tokens": 850}})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    v = default_live_vision()
    assert isinstance(v, ChatVision) and v.model == "deepseek-flash"
    v.llm.client = OpenAI(base_url="https://example.invalid/v1", api_key="test",
                          http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    call = v.read_anomaly("flight_01", "A07", results[0].crops["A07"])
    body = seen["body"]
    assert body["response_format"] == {"type": "json_object"} and body["thinking"] == {"type": "disabled"}
    assert body["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert call.reading.kind == "hot_cell" and call.cost_usd == pytest.approx((800 * 0.30 + 50 * 1.20) / 1e6)


def test_app_smoke():
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
    at.run()
    at.button[0].click().run()
    assert not at.exception
    assert any("needs review" in m.value for m in at.markdown)
