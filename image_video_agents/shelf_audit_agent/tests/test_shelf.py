"""Offline tests: synthetic shelf photos + saved model readings. No API key needed."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shelf_agent.audit import audit_photo, load_planogram, score_against_truth  # noqa: E402
from shelf_agent.pixels import read_shelves  # noqa: E402
from shelf_agent.report import write_reports  # noqa: E402
from shelf_agent.schemas import ShelfReading  # noqa: E402
from shelf_agent.vision import MockVision  # noqa: E402

PLAN = ROOT / "samples" / "planogram.json"
PHOTOS = ROOT / "samples" / "photos"


@pytest.fixture(scope="session", autouse=True)
def photos():
    if not (PHOTOS / "store_B_bay07.jpg").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_photos.py")], check=True)


@pytest.fixture(scope="session")
def results():
    plan = load_planogram(PLAN)
    v = MockVision(ROOT / "samples" / "mock_readings.json")
    return [audit_photo(p, plan, v) for p in sorted(PHOTOS.glob("*.jpg"))]


def test_pixels_find_shelves_and_gaps():
    plan = load_planogram(PLAN)
    a = read_shelves(PHOTOS / "store_A_bay07.jpg", plan)
    assert len(a.shelf_edges) == 3 and a.gaps == []
    b = read_shelves(PHOTOS / "store_B_bay07.jpg", plan)
    missing = {sku: n for g in b.gaps for sku, n in g.missing.items()}
    assert missing == {"SF-MUE-750": 2.0, "SF-JUA-1L": 4.0}


def test_findings_match_truth(results):
    score = score_against_truth(results, ROOT / "samples" / "ground_truth.json")
    assert score["precision"] == 1.0 and score["recall"] == 1.0


def test_two_signal_rules(results):
    b = next(r for r in results if r.photo.name == "store_B_bay07.jpg")
    by = {f.sku: f for f in b.findings}
    assert by["SF-JUA-1L"].type == "OUT_OF_STOCK" and by["SF-JUA-1L"].evidence == "model+pixels"
    # model said 2 muesli facings, pixels say 1: the agent asks for a recount instead of trusting either
    assert by["SF-MUE-750"].type == "RECOUNT"
    assert b.tasks[0].startswith("Restock Apple Juice")


def test_scores_and_reports(results, tmp_path):
    a = next(r for r in results if r.photo.name == "store_A_bay07.jpg")
    assert a.scores["osa"] == 1.0 and a.tasks == []
    c = next(r for r in results if r.photo.name == "store_C_bay07.jpg")
    assert c.scores["price_accuracy"] < 1.0
    paths = write_reports(results, tmp_path)
    rows = list(csv.DictReader(paths["rollup"].open()))
    assert [r["photo"] for r in rows] == ["store_A_bay07.jpg", "store_B_bay07.jpg", "store_C_bay07.jpg"]
    assert (tmp_path / "annotated" / "store_B_bay07.jpg").exists()
    assert "Restock" in (tmp_path / "store_B_bay07.md").read_text()


def test_unusable_photo_short_circuits(tmp_path):
    plan = load_planogram(PLAN)

    class Blurry(MockVision):
        def __init__(self):
            pass

        def read(self, photo, planogram):
            from shelf_agent.vision import VisionCall
            return VisionCall(ShelfReading(usable=False, quality_issue="photo is blurred", shelves=[]), "mock")

    r = audit_photo(PHOTOS / "store_A_bay07.jpg", plan, Blurry())
    assert [f.type for f in r.findings] == ["PHOTO_UNUSABLE"] and r.scores["osa"] is None


def _fake_chat_client(seen: dict, content: str):
    from openai import OpenAI
    try:  # newer openai SDKs ship their HTTP layer as httpx2
        import httpx2 as httpx
    except ImportError:
        import httpx

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 1750, "completion_tokens": 600, "total_tokens": 2350},
        })

    return OpenAI(base_url="https://example.invalid/v1", api_key="test",
                  http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_deepseek_request_shape(monkeypatch):
    from shelf_agent.vision import ChatVision, default_live_vision

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    v = default_live_vision()
    assert isinstance(v, ChatVision) and v.model == "deepseek-flash"
    fixture = json.loads((ROOT / "samples" / "mock_readings.json").read_text())["store_A_bay07.jpg"]
    seen: dict = {}
    v.llm.client = _fake_chat_client(seen, json.dumps(fixture))
    call = v.read(PHOTOS / "store_A_bay07.jpg", load_planogram(PLAN))
    body = seen["body"]
    assert body["response_format"] == {"type": "json_object"} and body["thinking"] == {"type": "disabled"}
    assert body["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert "SF-JUA-1L" in body["messages"][1]["content"][1]["text"]
    assert call.cost_usd == pytest.approx((1750 * 0.30 + 600 * 1.20) / 1e6)
    assert len(call.reading.shelves) == 3
