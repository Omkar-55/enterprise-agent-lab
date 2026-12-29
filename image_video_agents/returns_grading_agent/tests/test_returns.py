"""Offline tests: synthetic returns, photos and catalog images + saved model assessments. No API key needed."""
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

from returns_agent.grading import (AUTO, HOLD, ON_RECEIPT, REVIEW, Product, Return, decide,  # noqa: E402
                                   grade_from_defects, grade_returns, load_policy, load_products, load_returns, score)
from returns_agent.photo_checks import catalog_match, dhash, hamming, photo_facts  # noqa: E402
from returns_agent.report import write_reports  # noqa: E402
from returns_agent.schemas import ReturnAssessment  # noqa: E402
from returns_agent.vision import MockVision  # noqa: E402

S = ROOT / "samples"
POLICY = load_policy(ROOT / "rules" / "returns_policy.json")


@pytest.fixture(scope="session", autouse=True)
def sample_data():
    if not (S / "photos" / "RET-506_1.jpg").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_returns.py")], check=True)


@pytest.fixture(scope="session")
def results():
    return grade_returns(load_returns(S / "returns.csv"), load_products(S / "products.csv"), S / "photos",
                         S / "catalog", MockVision(S / "mock_assessments.json"), POLICY)


def test_decisions_match_truth(results):
    s = score(results, S / "ground_truth.json")
    assert s == {"decision_accuracy": 1.0, "grade_accuracy": 1.0, "auto_refund_leakage": []}
    truth = json.loads((S / "ground_truth.json").read_text())
    for r in results:
        if "refund_inr" in truth[r.ret.return_id]:
            assert r.refund_inr == pytest.approx(truth[r.ret.return_id]["refund_inr"])


def test_catalog_image_is_caught_without_the_model():
    hashes = {p.stem: dhash(p) for p in (S / "catalog").glob("*.jpg")}
    assert catalog_match(photo_facts(S / "photos" / "RET-505_1.jpg"), hashes)[0] == "HP-ORB-200"
    for n in ("RET-501", "RET-502", "RET-503", "RET-504", "RET-506"):
        assert catalog_match(photo_facts(S / "photos" / f"{n}_1.jpg"), hashes) is None


def test_grade_rules():
    def a(*defects):
        return ReturnAssessment.model_validate({"usable": True, "item_seen": "x", "item_matches_order": True,
                                                "defects": [dict(zip(("type", "severity", "location"), d)) for d in defects]})
    assert grade_from_defects(a()) == "A"
    assert grade_from_defects(a(("scratch", "minor", "lid"), ("stain", "minor", "base"))) == "B"
    assert grade_from_defects(a(("scratch", "minor", "a"), ("scratch", "minor", "b"), ("used_wear", "minor", "c"))) == "C"
    assert grade_from_defects(a(("dent", "major", "side"))) == "C"
    assert grade_from_defects(a(("missing_part", "major", "cable"))) == "D"


def test_never_auto_rejects_and_big_refunds_go_to_a_person():
    clean = ReturnAssessment(usable=True, item_seen="tv", item_matches_order=True)
    tv = Product("TV-1", "55in TV", "electronics", 42000)
    r = decide(Return("R1", "O1", "TV-1", date(2026, 12, 1), "changed my mind", date(2026, 12, 5), ["x.jpg"]), tv,
               clean, POLICY, [])
    assert r.decision == REVIEW and "auto-refund limit" in r.reasons[-1]
    late = decide(Return("R2", "O2", "TV-1", date(2026, 1, 1), "defective", date(2026, 12, 5), ["x.jpg"]), tv,
                  clean, POLICY, [])
    assert late.decision == REVIEW  # out of window: a person, never an automatic no
    unseen = decide(Return("R3", "O3", "TV-1", date(2026, 12, 1), "defective", date(2026, 12, 3), ["x.jpg"]),
                    Product("K", "Kettle", "home", 2000), clean, POLICY, [])
    assert unseen.decision == ON_RECEIPT and unseen.refund_inr == 2000


def test_seller_fault_gets_full_refund_and_carrier_claim(results):
    r = next(r for r in results if r.ret.return_id == "RET-503")
    assert r.decision == AUTO and r.refund_inr == r.product.price_inr and r.grade == "C"
    assert any("carrier damage claim" in x for x in r.reasons)


def test_reports(results, tmp_path):
    paths = write_reports(results, S / "photos", tmp_path)
    rows = list(csv.DictReader(paths["queue"].open()))
    assert {r["decision"] for r in rows} == {AUTO, HOLD, REVIEW}
    assert paths["sheet"].exists() and "Wrong item in the photo" in paths["queue"].read_text()
    assert "HOLD" in paths["notes"].read_text()


def test_hash_distance_sanity():
    a, b = photo_facts(S / "catalog" / "HP-ORB-200.jpg"), photo_facts(S / "photos" / "RET-502_1.jpg")
    assert hamming(a.hash, b.hash) > 20  # a real photo of the same product is not "the catalog image"


def test_deepseek_request_shape(monkeypatch):
    from openai import OpenAI
    try:  # newer openai SDKs ship their HTTP layer as httpx2
        import httpx2 as httpx
    except ImportError:
        import httpx

    from returns_agent.vision import ChatVision, default_live_vision

    seen = {}
    fixture = json.loads((S / "mock_assessments.json").read_text())["RET-502_1.jpg"]

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": json.dumps(fixture)}}],
            "usage": {"prompt_tokens": 1100, "completion_tokens": 200, "total_tokens": 1300}})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    v = default_live_vision()
    assert isinstance(v, ChatVision) and v.model == "deepseek-flash"
    v.llm.client = OpenAI(base_url="https://example.invalid/v1", api_key="test",
                          http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    call = v.assess(S / "photos" / "RET-502_1.jpg", "Return RET-502. Ordered product: Orbit ANC Headphones.")
    body = seen["body"]
    assert body["response_format"] == {"type": "json_object"} and body["thinking"] == {"type": "disabled"}
    assert body["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert "item_matches_order" in body["messages"][0]["content"]
    assert call.assessment.defects[0].type == "scratch"
    assert call.cost_usd == pytest.approx((1100 * 0.30 + 200 * 1.20) / 1e6)
