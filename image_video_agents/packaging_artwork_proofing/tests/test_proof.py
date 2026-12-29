"""Offline tests: synthetic artworks + copy deck + saved readings. No API key needed."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from proof_agent import ean  # noqa: E402
from proof_agent.proof import (APPROVE, RETURN, changed_regions, ink_height_mm, load_json, proof,  # noqa: E402
                               proof_all, score, word_diff)
from proof_agent.report import write_reports  # noqa: E402
from proof_agent.schemas import ArtworkReading  # noqa: E402
from proof_agent.vision import MockVision  # noqa: E402

S = ROOT / "samples"
ART = S / "artwork"
DECK = load_json(S / "copy_deck.json")
RULES = load_json(ROOT / "rules" / "proof_rules.json")


@pytest.fixture(scope="session", autouse=True)
def sample_data():
    if not (ART / "proof_D.png").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_artwork.py")], check=True)


@pytest.fixture(scope="session")
def results():
    return proof_all([ART / f"proof_{k}.png" for k in "ABCD"], ART / "v1_approved.png", DECK, RULES,
                     MockVision(S / "mock_readings.json"))


def test_matches_truth(results):
    assert score(results, S / "ground_truth.json") == {"decision_accuracy": 1.0, "finding_recall": 1.0,
                                                       "approved_in_error": [], "unexpected_findings": {}}


def test_ean13():
    assert ean.check_digit("890123456790") == 6
    assert ean.problem("8901234567906") is None
    assert "check digit" in ean.problem("8901234567903")
    assert len(ean.bars("8901234567906")) == 95


def test_pixel_diff_finds_only_what_changed():
    boxes = changed_regions(ART / "proof_A.png", ART / "proof_B.png", RULES["diff_threshold"], RULES["diff_min_area_px"])
    assert len(boxes) == 1
    nut = json.loads((S / "mock_readings.json").read_text())["proof_B.png"]["nutrition_box"]
    b = boxes[0]
    assert nut[0] <= b[0] and b[2] <= nut[2] and nut[1] <= b[1] and b[3] <= nut[3]  # inside the nutrition panel


def test_unrequested_change_is_caught_even_if_the_reading_looks_right():
    # the model reads proof B's sodium as the approved 480: only the pixel diff still catches the edit
    rd = json.loads((S / "mock_readings.json").read_text())["proof_B.png"]
    rd["nutrition"] = [dict(r, value="480") if r["name"] == "Sodium (mg)" else r for r in rd["nutrition"]]
    r = proof(ART / "proof_B.png", ART / "v1_approved.png", DECK, RULES, ArtworkReading.model_validate(rd))
    assert r.decision == RETURN and [f.code for f in r.findings] == ["UNREQUESTED_CHANGE"]


def test_net_quantity_height_from_pixels():
    m = json.loads((S / "mock_readings.json").read_text())
    box = lambda k: next(f["box"] for f in m[f"proof_{k}.png"]["fields"] if f["field"] == "net_quantity")  # noqa: E731
    assert ink_height_mm(ART / "proof_A.png", box("A"), RULES["px_per_mm"]) >= 4.0
    assert ink_height_mm(ART / "proof_D.png", box("D"), RULES["px_per_mm"]) < 3.0


def test_word_diff():
    assert word_diff("Net Wt. 150 g", "Net Wt. 15O g") == "'150' → '15O'"


def test_reports(results, tmp_path):
    paths = write_reports(results, ART, DECK, tmp_path)
    rows = list(csv.DictReader(paths["csv"].open()))
    assert {r["decision"] for r in rows} == {APPROVE, RETURN}
    assert paths["sheet"].exists() and "CR-2041" in paths["report"].read_text()


def test_deepseek_request_shape(monkeypatch):
    from openai import OpenAI
    try:  # newer openai SDKs ship their HTTP layer as httpx2
        import httpx2 as httpx
    except ImportError:
        import httpx

    from proof_agent.vision import ChatVision, default_live_vision

    seen = {}
    fixture = json.loads((S / "mock_readings.json").read_text())["proof_C.png"]

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": json.dumps(fixture)}}],
            "usage": {"prompt_tokens": 1200, "completion_tokens": 600, "total_tokens": 1800}})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    v = default_live_vision()
    assert isinstance(v, ChatVision) and v.model == "deepseek-flash"
    v.llm.client = OpenAI(base_url="https://example.invalid/v1", api_key="test",
                          http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    call = v.assess(ART / "proof_C.png", "Artwork proof for SKU KF-CHIPS-150.")
    body = seen["body"]
    assert body["response_format"] == {"type": "json_object"} and body["thinking"] == {"type": "disabled"}
    assert body["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert "Never correct a typo" in body["messages"][0]["content"]
    assert call.assessment.barcode_digits == "8901234567903"
    assert call.cost_usd == pytest.approx((1200 * 0.30 + 600 * 1.20) / 1e6)
