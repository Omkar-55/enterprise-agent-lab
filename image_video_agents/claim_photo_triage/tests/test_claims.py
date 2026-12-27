"""Offline tests: synthetic claims and photos + saved model assessments. No API key needed."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from claim_agent.forensics import find_reuse, hamming, photo_facts, photo_signals  # noqa: E402
from claim_agent.report import write_reports  # noqa: E402
from claim_agent.triage import FAST, REVIEW, SIU, load_claims, load_rules, score_routes, triage  # noqa: E402
from claim_agent.vision import MockVision  # noqa: E402

PHOTOS = ROOT / "samples" / "photos"


@pytest.fixture(scope="session", autouse=True)
def sample_claims():
    if not (PHOTOS / "CLM-1003_1.jpg").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_claims.py")], check=True)


@pytest.fixture(scope="session")
def results():
    return triage(load_claims(ROOT / "samples" / "claims.csv"), PHOTOS,
                  MockVision(ROOT / "samples" / "mock_assessments.json"), load_rules(ROOT / "rules" / "repair_costs.json"))


def test_routes_match_truth(results):
    s = score_routes(results, ROOT / "samples" / "ground_truth.json")
    assert s["route_accuracy"] == 1.0 and s["fast_track_leakage"] == []


def test_reuse_flags_only_the_later_claim(results):
    by = {r.claim.claim_id: r for r in results}
    assert by["CLM-1003"].route == SIU and by["CLM-1001"].route == FAST
    assert any("reused on later claim CLM-1003" in x for x in by["CLM-1001"].reasons)


def test_dhash_survives_resize_but_separates_scenes():
    a, b = photo_facts(PHOTOS / "CLM-1001_1.jpg"), photo_facts(PHOTOS / "CLM-1003_1.jpg")
    assert hamming(a.hash, b.hash) <= 20  # resized + sharpened copy
    others = [photo_facts(p) for p in PHOTOS.glob("*.jpg") if p.name not in {"CLM-1001_1.jpg", "CLM-1003_1.jpg"}]
    assert all(hamming(a.hash, o.hash) > 20 for o in others)


def test_exif_and_quality_signals():
    f = photo_facts(PHOTOS / "CLM-1004_1.jpg")
    codes = {s.code for s in photo_signals(f, date(2026, 12, 15))}
    assert {"PHOTO_BEFORE_INCIDENT", "EDITED_PHOTO"} <= codes
    dark = {s.code for s in photo_signals(photo_facts(PHOTOS / "CLM-1005_1.jpg"), date(2026, 12, 20))}
    assert {"TOO_DARK", "BLURRY"} <= dark


def test_estimate_and_inflation(results):
    r = next(r for r in results if r.claim.claim_id == "CLM-1002")
    assert r.route == REVIEW and r.estimate == 14000
    assert any("6.1x" in x for x in r.reasons) and any("rear_door" in x for x in r.reasons)


def test_reports(results, tmp_path):
    paths = write_reports(results, PHOTOS, tmp_path)
    rows = list(csv.DictReader(paths["queue"].open()))
    assert {r["route"] for r in rows} == {FAST, REVIEW, SIU}
    assert paths["sheet"].exists() and "SIU_REFERRAL" in paths["notes"].read_text()


def test_find_reuse_order():
    a, b = photo_facts(PHOTOS / "CLM-1001_1.jpg"), photo_facts(PHOTOS / "CLM-1003_1.jpg")
    sig = find_reuse({"X": [a], "Y": [b]}, {"X": date(2026, 12, 20), "Y": date(2026, 12, 1)})
    assert sig["X"][0].code == "PHOTO_REUSED" and sig["Y"][0].code == "PHOTO_COPIED_LATER"


def test_deepseek_request_shape(monkeypatch):
    from openai import OpenAI
    try:  # newer openai SDKs ship their HTTP layer as httpx2
        import httpx2 as httpx
    except ImportError:
        import httpx

    from claim_agent.vision import ChatVision, default_live_vision

    seen = {}
    fixture = json.loads((ROOT / "samples" / "mock_assessments.json").read_text())["CLM-1002_1.jpg"]

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": json.dumps(fixture)}}],
            "usage": {"prompt_tokens": 1200, "completion_tokens": 240, "total_tokens": 1440}})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    v = default_live_vision()
    assert isinstance(v, ChatVision) and v.model == "deepseek-flash"
    v.llm.client = OpenAI(base_url="https://example.invalid/v1", api_key="test",
                          http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    call = v.assess(PHOTOS / "CLM-1002_1.jpg", "Claim CLM-1002. Policy vehicle colour: grey.")
    body = seen["body"]
    assert body["response_format"] == {"type": "json_object"} and body["thinking"] == {"type": "disabled"}
    assert body["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert call.assessment.damaged_parts[0].part == "front_door"
    assert call.cost_usd == pytest.approx((1200 * 0.30 + 240 * 1.20) / 1e6)
