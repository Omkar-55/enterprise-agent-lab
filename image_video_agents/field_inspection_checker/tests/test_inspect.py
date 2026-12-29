"""Offline tests: synthetic jobs and photos (with EXIF time and GPS) + saved model readings."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from inspect_agent.check import ACCEPT, AUDIT, RETURN, check_jobs, load_jobs, load_rules, norm_serial, score  # noqa: E402
from inspect_agent.photo_meta import distance_m, read_meta  # noqa: E402
from inspect_agent.report import write_reports  # noqa: E402
from inspect_agent.vision import MockVision  # noqa: E402

PHOTOS = ROOT / "samples" / "photos"
RULES = load_rules(ROOT / "rules" / "checklists.json")


@pytest.fixture(scope="session", autouse=True)
def sample_jobs():
    if not (PHOTOS / "JOB-205_serial.jpg").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_jobs.py")], check=True)


@pytest.fixture(scope="session")
def results():
    return check_jobs(load_jobs(ROOT / "samples" / "jobs.csv"), PHOTOS, MockVision(ROOT / "samples" / "mock_readings.json"), RULES)


def test_verdicts_and_codes_match_truth(results):
    s = score(results, ROOT / "samples" / "ground_truth.json")
    assert s == {"verdict_accuracy": 1.0, "missed_codes": {}, "extra_codes": {}}
    assert [r.verdict for r in results] == [ACCEPT, RETURN, RETURN, AUDIT, AUDIT]


def test_exif_time_and_gps_are_read():
    m = read_meta(PHOTOS / "JOB-201_site.jpg")
    assert m.taken is not None and m.taken.hour == 10
    assert distance_m(m.lat, m.lon, 12.9716, 77.5946) < 5


def test_blurred_photo_is_not_trusted_even_if_model_reads_it(results, monkeypatch):
    data = json.loads((ROOT / "samples" / "mock_readings.json").read_text())
    data["JOB-203_serial.jpg"] = {**data["JOB-201_serial.jpg"], "serial": "MTR60077C"}  # an over-confident model
    path = ROOT / "samples" / ".tmp_mock.json"
    path.write_text(json.dumps(data))
    try:
        r = check_jobs(load_jobs(ROOT / "samples" / "jobs.csv")[2:3], PHOTOS, MockVision(path), RULES)[0]
    finally:
        path.unlink()
    assert "UNREADABLE_SHOT" in {x.code for x in r.findings}  # pixel sharpness still sends it back


def test_message_to_technician(results):
    r = next(r for r in results if r.job.job_id == "JOB-203")
    assert "7315.2" in r.tech_message and "retake" in r.tech_message
    assert next(r for r in results if r.job.job_id == "JOB-204").tech_message == ""  # audits are not sent to the tech


def test_serial_normalisation():
    assert norm_serial("sn mtr-48213 k") == "SNMTR48213K"


def test_reports(results, tmp_path):
    shots = list(RULES["job_types"]["meter_replacement"]["required_shots"])
    paths = write_reports(results, PHOTOS, tmp_path, shots)
    rows = list(csv.DictReader(paths["review"].open()))
    assert len(rows) == 5 and paths["sheet"].exists() and "Send to audit" in paths["summary"].read_text()


def test_deepseek_request_shape(monkeypatch):
    from openai import OpenAI
    try:  # newer openai SDKs ship their HTTP layer as httpx2
        import httpx2 as httpx
    except ImportError:
        import httpx

    from inspect_agent.vision import ChatVision, default_live_vision

    seen = {}
    fixture = json.loads((ROOT / "samples" / "mock_readings.json").read_text())["JOB-201_old_meter.jpg"]

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(fixture)}}],
            "usage": {"prompt_tokens": 1250, "completion_tokens": 120, "total_tokens": 1370}})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    v = default_live_vision()
    assert isinstance(v, ChatVision)
    v.llm.client = OpenAI(base_url="https://example.invalid/v1", api_key="test",
                          http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    call = v.read(PHOTOS / "JOB-201_old_meter.jpg", "Job JOB-201")
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert seen["body"]["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert call.reading.meter_reading_kwh == 4821.6
