"""Offline tests: synthetic catalog + saved vision responses. No API key needed."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from catalog_agent.copy_checks import banned_hits, check_copy  # noqa: E402
from catalog_agent.image_checks import check_image, same_color_family  # noqa: E402
from catalog_agent.pipeline import AUTO_FIXED, NEEDS_HUMAN, PASS, load_rules, run  # noqa: E402
from catalog_agent.report import write_reports  # noqa: E402
from catalog_agent.vision import MockVision  # noqa: E402

RULES = ROOT / "rules" / "channels.json"


@pytest.fixture(scope="session", autouse=True)
def sample_catalog():
    if not (ROOT / "samples" / "skus.csv").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_catalog.py")], check=True)


@pytest.fixture(scope="session")
def summary(tmp_path_factory):
    out = tmp_path_factory.mktemp("run")
    s = run(ROOT / "samples" / "skus.csv", ROOT / "samples" / "images", out,
            MockVision(ROOT / "samples" / "mock_vision.json"), RULES, workers=2)
    return s, out


def test_expected_verdicts(summary):
    s, _ = summary
    status = {r.sku.sku: r.status for r in s.results}
    assert status == {"MUG-1001": PASS, "TEE-2014": AUTO_FIXED, "BTL-0207": NEEDS_HUMAN,
                      "SNK-3300": AUTO_FIXED, "HPH-0909": NEEDS_HUMAN, "LMP-0005": NEEDS_HUMAN}
    codes = {r.sku.sku: {i.code for i in r.all_issues} for r in s.results}
    assert "COLOR_MISMATCH" in codes["BTL-0207"]
    assert "TEXT_OVERLAY" in codes["HPH-0909"] and "SOURCE_TITLE_CLAIM" in codes["HPH-0909"]
    assert {"LOW_RESOLUTION", "BLURRY"} <= codes["LMP-0005"]


def test_fixed_images_pass_rules(summary):
    s, _ = summary
    rules = load_rules(RULES)["marketplace"]
    for r in s.results:
        if r.status == AUTO_FIXED:
            assert r.fixed_image.exists()
            assert check_image(r.fixed_image, rules).issues == []
            assert Image.open(r.fixed_image).size == (2000, 2000)


def test_reports_written(summary):
    s, out = summary
    paths = write_reports(s, out)
    rows = list(csv.DictReader(paths["review_queue"].open()))
    assert len(rows) == 6
    feed = list(csv.DictReader(paths["copy_feed"].open()))
    assert all(len(r["alt_text"]) <= 125 for r in feed)
    assert "NEEDS_HUMAN" in paths["report"].read_text()


def test_copy_rules():
    rules = load_rules(RULES)["marketplace"]
    assert banned_hits("Best Ever headphones, 50% OFF", rules["banned_claims"]) == ["best", "% off"]
    assert banned_hits("Bestway bottle", rules["banned_claims"]) == ["best"]  # word-start match, flags for review
    issues = check_copy("Image of a mug" + "x" * 130, "Mug", ["a"], "Northwind", rules)
    assert {i.code for i in issues} >= {"ALT_TOO_LONG", "ALT_REDUNDANT_PREFIX", "TITLE_NO_BRAND", "TOO_FEW_BULLETS"}


def test_color_families():
    assert same_color_family("navy", "blue")
    assert same_color_family("grey", "Silver")
    assert not same_color_family("green", "black")


def test_openrouter_request_over_http(monkeypatch):
    """Drive the real OpenAI SDK against a fake OpenRouter endpoint and inspect the HTTP body."""
    from openai import OpenAI
    try:
        import httpx2 as httpx
    except ImportError:
        import httpx

    from catalog_agent.schemas import load_skus
    from catalog_agent.vision import OpenRouterVision

    fixture = json.loads((ROOT / "samples" / "mock_vision.json").read_text())["MUG-1001"]
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "google/gemini-3.5-flash-lite",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": json.dumps(fixture)}}],
            "usage": {"prompt_tokens": 1400, "completion_tokens": 220, "total_tokens": 1620, "cost": 0.00097},
        })

    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    v = OpenRouterVision()
    v.or_client.client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key="test",
                                http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    sku = load_skus(ROOT / "samples" / "skus.csv")[0]
    call = v.analyze(ROOT / "samples" / "images" / sku.image_file, sku, load_rules(RULES)["marketplace"])
    body = seen["body"]
    assert body["model"] == "google/gemini-3.5-flash-lite"
    assert body["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert "Northwind" in body["messages"][1]["content"][1]["text"]
    assert call.cost_usd == 0.00097 and call.result.matches_sku
