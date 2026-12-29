"""CLI: python -m arch_agent samples/loan_assistant_A.png --mock"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .report import write_review
from .review import review, review_image, risk_score, score_against_truth
from .vision import MockVision, default_live_vision

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="arch_agent", description="Review architecture diagrams for design risks.")
    p.add_argument("diagrams", nargs="+", help="PNG/JPG diagrams (exports or whiteboard photos)")
    p.add_argument("--out", default="outputs/design_review")
    p.add_argument("--mock", action="store_true", help="Replay saved graphs for the sample diagrams")
    p.add_argument("--mock-fixture", default=str(ROOT / "samples" / "mock_diagrams.json"))
    p.add_argument("--provider", choices=["deepseek", "openrouter"], default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--truth", default=None)
    a = p.parse_args(argv)
    try:
        vision = MockVision(a.mock_fixture) if a.mock else default_live_vision(a.provider, a.model)
        all_risks = {}
        for d in a.diagrams:
            call = vision.read(Path(d))
            risks = review_image(Path(d), call.diagram)
            write_review(Path(d), call.diagram, risks, {"model": call.model, "cost_usd": call.cost_usd}, Path(a.out))
            all_risks[Path(d).name] = risks
            print(f"{Path(d).name}: risk score {risk_score(risks)} · {len(call.diagram.nodes)} components, "
                  f"{len(call.diagram.edges)} connections read")
            for r in risks:
                print(f"   [{r.severity}] {r.title}: {r.evidence}")
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"\nReviews in {a.out}")
    if a.truth:
        print("Eval:", json.dumps(score_against_truth(all_risks, a.truth)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
