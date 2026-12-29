"""Offline tests: the risk rules on the sample graphs, unit cases, and the live request shape."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arch_agent.report import write_review  # noqa: E402
from arch_agent.review import review, risk_score, score_against_truth, to_mermaid  # noqa: E402
from arch_agent.schemas import Diagram  # noqa: E402
from arch_agent.vision import MockVision  # noqa: E402

S = ROOT / "samples"


@pytest.fixture(scope="session", autouse=True)
def diagrams():
    if not (S / "loan_assistant_A.png").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_diagrams.py")], check=True)


def graph(name):
    return MockVision(S / "mock_diagrams.json").read(S / name).diagram


def test_samples_match_truth():
    res = {n: review(graph(n)) for n in ("loan_assistant_A.png", "loan_assistant_B.png")}
    s = score_against_truth(res, S / "ground_truth.json")
    assert s["precision"] == 1.0 and s["recall"] == 1.0
    assert risk_score(res["loan_assistant_B.png"]) == 0 and risk_score(res["loan_assistant_A.png"]) > 20


def g(nodes, edges, public=("Public",)):
    return Diagram.model_validate({"nodes": nodes, "edges": edges, "public_zones": list(public)})


def test_guardrail_breaks_the_pii_path():
    nodes = [{"id": "u", "label": "User", "type": "user", "zone": "Public"},
             {"id": "gw", "label": "Gateway", "type": "gateway", "zone": "Public", "replicas": 2},
             {"id": "s", "label": "Svc", "type": "service", "zone": "Private", "replicas": 2},
             {"id": "db", "label": "Accounts", "type": "database", "zone": "Private", "holds_pii": True, "replicas": 2},
             {"id": "m", "label": "LLM", "type": "llm", "zone": "Private"},
             {"id": "mon", "label": "Logs", "type": "monitoring", "zone": "Private"}]
    edges = [{"source": "u", "target": "gw", "label": "HTTPS"}, {"source": "gw", "target": "s", "label": "HTTPS"},
             {"source": "s", "target": "db", "label": "SQL/TLS"}, {"source": "s", "target": "m", "label": "prompt"}]
    assert "PII_TO_LLM_NO_GUARDRAIL" in {r.code for r in review(g(nodes, edges))}
    nodes.append({"id": "gr", "label": "Redact", "type": "guardrail", "zone": "Private"})
    edges = edges[:-1] + [{"source": "s", "target": "gr", "label": "prompt"}, {"source": "gr", "target": "m", "label": "redacted"}]
    assert review(g(nodes, edges)) == []


def test_https_inside_one_zone_is_fine_but_http_across_is_not():
    nodes = [{"id": "a", "label": "A", "type": "web", "zone": "Public", "replicas": 2},
             {"id": "b", "label": "B", "type": "service", "zone": "Private", "replicas": 2}]
    codes = {r.code for r in review(g(nodes, [{"source": "a", "target": "b", "label": "http"}]))}
    assert "UNENCRYPTED_HOP" in codes
    codes = {r.code for r in review(g(nodes, [{"source": "a", "target": "b", "label": "HTTPS"}]))}
    assert "UNENCRYPTED_HOP" not in codes


def test_mermaid_and_report(tmp_path):
    dg = graph("loan_assistant_A.png")
    risks = review(dg)
    mm = to_mermaid(dg, risks)
    assert mm.startswith("flowchart LR") and "class n2,n3,n4,n5 hot" in mm
    paths = write_review(S / "loan_assistant_A.png", dg, risks, {"model": "mock", "cost_usd": 0.0}, tmp_path)
    assert paths["card"].exists() and paths["card"].stat().st_size > 10_000
    assert "```mermaid" in paths["markdown"].read_text()
    assert json.loads(paths["json"].read_text())["risk_score"] == risk_score(risks)


def test_deepseek_request_shape(monkeypatch):
    from openai import OpenAI
    try:  # newer openai SDKs ship their HTTP layer as httpx2
        import httpx2 as httpx
    except ImportError:
        import httpx

    from arch_agent.vision import ChatVision, default_live_vision

    seen = {}
    fixture = json.loads((S / "mock_diagrams.json").read_text())["loan_assistant_B.png"]

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(fixture)}}],
            "usage": {"prompt_tokens": 1300, "completion_tokens": 700, "total_tokens": 2000}})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    v = default_live_vision()
    assert isinstance(v, ChatVision)
    v.llm.client = OpenAI(base_url="https://example.invalid/v1", api_key="test",
                          http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    call = v.read(S / "loan_assistant_B.png")
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert "JSON schema" in seen["body"]["messages"][0]["content"]
    assert len(call.diagram.nodes) == 10
