"""CLI: python -m a11y_agent samples/signin_A.png samples/signin_B.png --mock"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .audit import audit, score_against_truth
from .report import write_report
from .vision import MockVision, default_live_vision

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="a11y_agent", description="WCAG checks on app screenshots.")
    p.add_argument("screenshots", nargs="+")
    p.add_argument("--scale", type=float, default=2.0, help="Pixels per point: 2 or 3 for phone screenshots, 1 for web")
    p.add_argument("--web", action="store_true", help="Web screen: no 44 pt platform warning, WCAG 24 px only")
    p.add_argument("--out", default="outputs/a11y")
    p.add_argument("--mock", action="store_true", help="Replay saved element lists, no key needed")
    p.add_argument("--mock-fixture", default=str(ROOT / "samples" / "mock_elements.json"))
    p.add_argument("--provider", choices=["deepseek", "openrouter"], default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--truth", default=None)
    a = p.parse_args(argv)
    try:
        vision = MockVision(a.mock_fixture) if a.mock else default_live_vision(a.provider, a.model)
        results = []
        for s in a.screenshots:
            call = vision.read(Path(s))
            r = audit(s, call.reading, scale=a.scale, platform_min_pt=24 if a.web else 44)
            write_report(r, call.reading, {"model": call.model, "cost_usd": call.cost_usd,
                                           "input_tokens": call.input_tokens, "output_tokens": call.output_tokens},
                         Path(a.out))
            results.append(r)
            print(f"{Path(s).name}: {r.fails} failure(s), {len(r.issues) - r.fails} warning(s)")
            for i in r.issues:
                print(f"   #{i.element_id} [{i.severity}] {i.wcag}: {i.message}" + (f" -> {i.fix}" if i.fix else ""))
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"\nReports in {a.out}")
    if a.truth:
        print("Eval:", json.dumps(score_against_truth(results, a.truth)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
