"""CLI: python -m line_agent samples/clips/*.mp4 --mock"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from .analysis import check_clip, load_rules, score
from .report import LABEL, write_reports
from .vision import MockVision, default_live_vision

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="line_agent", description="Find and explain stops on a packing line from camera clips.")
    p.add_argument("clips", nargs="+")
    p.add_argument("--rules", default=str(ROOT / "rules" / "line_rules.json"))
    p.add_argument("--out", default="outputs/line_downtime")
    p.add_argument("--mock", action="store_true", help="Replay saved readings, no API key needed")
    p.add_argument("--mock-fixture", default=str(ROOT / "samples" / "mock_readings.json"))
    p.add_argument("--provider", choices=["deepseek", "openrouter"], default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--truth", default=None, help="Ground-truth JSON to score against")
    a = p.parse_args(argv)
    try:
        rules = load_rules(a.rules)
        vision = MockVision(a.mock_fixture) if a.mock else default_live_vision(a.provider, a.model)
        work = tempfile.mkdtemp(prefix="line_frames_")
        results = [check_clip(Path(c).stem, c, vision, rules, work) for c in a.clips]
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    paths = write_reports(results, a.out, rules)
    for r in results:
        stops = "; ".join(f"{LABEL[s.cause]} {s.start:.0f}-{s.end:.0f}s ({s.status})" for s in r.stops) or "no stops"
        print(f"{r.clip}  units {len(r.unit_times):>3}  OEE(A×P) {r.oee['oee_ap']:.0%}  {stops}")
        for w in r.warnings:
            print(f"  warning: {w}")
    print(f"\n{sum(r.model_calls for r in results)} model calls · est. ${sum(r.cost_usd for r in results):.4f} · "
          f"report in {paths['report']}")
    if a.truth:
        print("Eval:", json.dumps(score(results, a.truth)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
