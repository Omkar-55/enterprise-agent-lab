"""Offline tests: synthetic webinar recordings + saved readings. No API key needed (ffmpeg is)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from webinar_agent.publish import Cut, check_recording, load_rules, marked, merge, score, to_published  # noqa: E402
from webinar_agent.report import write_reports  # noqa: E402
from webinar_agent.vision import MockVision  # noqa: E402

S = ROOT / "samples"
RULES = load_rules(ROOT / "rules" / "publish_rules.json")
RECS = ["webinar_01", "webinar_02"]
pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")


@pytest.fixture(scope="session", autouse=True)
def sample_data():
    if not (S / "webinars" / "webinar_02.mp4").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_webinars.py")], check=True)


@pytest.fixture(scope="session")
def results(tmp_path_factory):
    work = tmp_path_factory.mktemp("work")
    v = MockVision(S / "mock_readings.json")
    return [check_recording(r, S / "webinars" / f"{r}.mp4", v, RULES, work) for r in RECS]


def test_matches_ground_truth(results):
    s = score(results, S / "ground_truth.json")
    assert s["cut_coverage"] == 1.0 and s["leaked_s"] == 0 and s["slides_right"] == "2/2" and s["chapters_right"] == "2/2"
    assert s["over_cut_s"] <= 1.0   # only the padding around the pop-up


def test_band_without_a_read_marking_goes_to_review(results):
    # the saved reading misses the roadmap's INTERNAL ONLY band; the pixel check still cuts it, for review
    r = results[0]
    assert r.verdict == "REVIEW_CUTS"
    assert any("Roadmap" in c.reason and "review" in c.status for c in r.cuts)


def test_revisited_slide_counted_once(results):
    ids = [s.slide_id for s in results[0].scan.scenes]
    assert len(ids) == 10 and len(set(ids)) == 9


def test_chapters_on_published_timeline(results):
    assert results[0].chapters[-1] == (33.2, "Q&A")   # 44 s minus 10.8 s of cuts


def test_marking_rules():
    assert marked(["INTERNAL ONLY - DO NOT DISTRIBUTE"], RULES) == ["do not distribute", "internal only"]
    assert marked(["How we keep your data confidential"], RULES) == []
    assert marked(["Confidential computing on v5"], RULES) == []
    assert marked(["Signal and noise"], RULES) == []   # "nda" must be a whole word


def test_merge_and_timeline():
    cuts = merge([Cut(10, 20, "a"), Cut(19, 25, "b"), Cut(40, 42, "c")])
    assert [(c.start, c.end) for c in cuts] == [(10, 25), (40, 42)]
    assert to_published(50, cuts) == 33


def test_reports_and_edited_video(results, tmp_path):
    videos = {r: S / "webinars" / f"{r}.mp4" for r in RECS}
    paths = write_reports(results, videos, tmp_path, RULES)
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height:format=duration", "-of", "json",
                          str(paths["webinar_01_published"])], capture_output=True, text=True, check=True)
    d = json.loads(out.stdout)
    assert d["streams"][0]["width"] == 960 and abs(float(d["format"]["duration"]) - 49.2) < 0.5
    edl = json.loads((tmp_path / "edit_list.json").read_text())
    assert edl["webinar_02"]["verdict"] == "PUBLISH_AFTER_EDIT"
    assert "00:17 Q&A" in (tmp_path / "report.md").read_text()


def test_live_request_shape(monkeypatch, results):
    try:
        import httpx2 as httpx
    except ImportError:
        import httpx
    from openai import OpenAI
    from webinar_agent.vision import ChatVision, default_live_vision

    seen = {}
    reading = json.loads((S / "mock_readings.json").read_text())["webinar_02"]["slides"][2]

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(reading)}}],
            "usage": {"prompt_tokens": 1100, "completion_tokens": 80, "total_tokens": 1180}})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    v = default_live_vision()
    assert isinstance(v, ChatVision) and v.model == "deepseek-flash"
    v.llm.client = OpenAI(base_url="https://example.invalid/v1", api_key="test",
                          http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    call = v.read_slide("webinar_02", 2, results[1].slides[2].png)
    body = seen["body"]
    assert body["response_format"] == {"type": "json_object"} and body["thinking"] == {"type": "disabled"}
    assert "An ordinary word in a sentence is not a marking" in body["messages"][0]["content"]
    assert call.reading.markings == ["CONFIDENTIAL - DRAFT"]


def test_app_smoke():
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
    at.run()
    at.button[0].click().run()
    assert not at.exception
    assert any("REVIEW_CUTS" in m.value for m in at.markdown)
