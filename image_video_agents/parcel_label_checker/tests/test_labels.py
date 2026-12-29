"""Offline tests: synthetic label photos + a dispatch manifest + saved label readings. No API key needed."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from label_agent.checks import s10_check_digit, smudge_score, tracking_problem, weight_problem  # noqa: E402
from label_agent.dispatch import DISPATCH, HOLD, RELABEL, check_batch, check_parcel, load_manifest, load_rules, score  # noqa: E402
from label_agent.report import write_reports  # noqa: E402
from label_agent.schemas import LabelReading  # noqa: E402
from label_agent.vision import MockVision  # noqa: E402

S = ROOT / "samples"
RULES = load_rules(ROOT / "rules" / "dispatch_rules.json")


@pytest.fixture(scope="session", autouse=True)
def sample_data():
    if not (S / "photos" / "PCL-708.jpg").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_labels.py")], check=True)


@pytest.fixture(scope="session")
def results():
    return check_batch(load_manifest(S / "manifest.csv"), S / "photos", MockVision(S / "mock_readings.json"), RULES)


def test_routes_match_truth(results):
    assert score(results, S / "ground_truth.json") == {"route_accuracy": 1.0, "finding_recall": 1.0,
                                                       "dispatched_in_error": []}


def test_s10_check_digit():
    # by hand: 4*8+7*6+3*4+1*2+2*3+4*5+8*9+2*7 = 200; 200 mod 11 = 2; 11 - 2 = 9
    assert s10_check_digit("47312482") == 9
    assert s10_check_digit("00000000") == 5  # 11 - 0 = 11 -> 5 by the S10 rule
    assert tracking_problem("RR473124829GB") is None
    assert "check digit" in tracking_problem("RR473124824GB")
    assert "format" in tracking_problem("RR47312482GB")
    assert tracking_problem("rr 4731 2482 9 gb") is None  # spaces and case as a model might return them


def test_weight_tolerance():
    assert weight_problem(1.00, 1.05, 0.10, 0.10) is None
    assert weight_problem(1.00, 2.85, 0.10, 0.10) is not None
    assert weight_problem(None, 1.0, 0.10, 0.10) == "no weight printed on the label"


def test_swap_names_the_partner(results):
    by = {r.parcel.parcel_id: r for r in results}
    assert by["PCL-704"].route == HOLD and "PCL-705" in by["PCL-704"].headline
    assert by["PCL-705"].route == HOLD and "PCL-704" in by["PCL-705"].headline


def test_smudge_needs_no_model():
    scores = {p.stem: smudge_score(p) for p in (S / "photos").glob("*.jpg")}
    assert scores["PCL-708"] < 0.5 and all(v > 0.9 for k, v in scores.items() if k != "PCL-708")


def test_pixel_smudge_overrides_a_confident_reading():
    parcels = load_manifest(S / "manifest.csv")
    p = next(x for x in parcels if x.parcel_id == "PCL-701")
    good = LabelReading.model_validate(json.loads((S / "mock_readings.json").read_text())["PCL-701.jpg"])
    assert check_parcel(p, good, RULES, [o for o in parcels if o is not p]) == []
    f = check_parcel(p, good, RULES, [o for o in parcels if o is not p], smudge=0.05)
    assert [x.code for x in f] == ["SMUDGED_REGION"] and f[0].route == RELABEL


def test_reports(results, tmp_path):
    paths = write_reports(results, S / "photos", tmp_path)
    rows = list(csv.DictReader(paths["gate"].open()))
    assert {r["route"] for r in rows} == {DISPATCH, RELABEL, HOLD}
    text = paths["notes"].read_text()
    assert "- [ ] **PCL-704** (HOLD)" in text and "PCL-701" in text.split("## Cleared")[1]
    assert paths["sheet"].exists()


def test_deepseek_request_shape(monkeypatch):
    from openai import OpenAI
    try:  # newer openai SDKs ship their HTTP layer as httpx2
        import httpx2 as httpx
    except ImportError:
        import httpx

    from label_agent.vision import ChatVision, default_live_vision

    seen = {}
    fixture = json.loads((S / "mock_readings.json").read_text())["PCL-702.jpg"]

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": json.dumps(fixture)}}],
            "usage": {"prompt_tokens": 1150, "completion_tokens": 180, "total_tokens": 1330}})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    v = default_live_vision()
    assert isinstance(v, ChatVision) and v.model == "deepseek-flash"
    v.llm.client = OpenAI(base_url="https://example.invalid/v1", api_key="test",
                          http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    call = v.assess(S / "photos" / "PCL-702.jpg", "Parcel PCL-702. Carrier: Swiftline Express.")
    body = seen["body"]
    assert body["response_format"] == {"type": "json_object"} and body["thinking"] == {"type": "disabled"}
    assert body["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert "Do not correct anything" in body["messages"][0]["content"]
    assert call.assessment.tracking_number == fixture["tracking_number"]
    assert call.cost_usd == pytest.approx((1150 * 0.30 + 180 * 1.20) / 1e6)
