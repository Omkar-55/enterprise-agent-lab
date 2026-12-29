"""CLI: python -m ppe_agent samples/clips/*.mp4 --mock"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from .report import LABEL, write_reports
from .safety import check_clip, load_rules, score
from .vision import MockVision, default_live_vision

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="ppe_agent", description="Check warehouse camera clips for PPE and forklift-lane safety.")
    p.add_argument("clips", nargs="+", help="Video clips named <camera_id>.mp4 (camera zones come from the rules file)")
    p.add_argument("--rules", default=str(ROOT / "rules" / "site_rules.json"))
    p.add_argument("--out", default="outputs/site_safety")
    p.add_argument("--mock", action="store_true", help="Replay saved frame readings, no API key needed")
    p.add_argument("--mock-fixture", default=str(ROOT / "samples" / "mock_readings.json"))
    p.add_argument("--provider", choices=["deepseek", "openrouter"], default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--truth", default=None, help="Ground-truth JSON to score against")
    a = p.parse_args(argv)
    try:
        rules = load_rules(a.rules)
        vision = MockVision(a.mock_fixture) if a.mock else default_live_vision(a.provider, a.model)
        work = tempfile.mkdtemp(prefix="ppe_frames_")
        results = [check_clip(Path(c).stem, c, vision, rules, work) for c in a.clips]
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    paths = write_reports(results, a.out)
    for r in results:
        line = "; ".join(f"{LABEL.get(i.code, i.code)} {i.start_s:.0f}-{i.end_s:.0f}s" for i in r.incidents) or "no breaches"
        print(f"{r.clip}  {r.verdict:<9} {line}")
    print(f"\n{sum(len(r.frames) for r in results)} frames · est. ${sum(r.cost_usd for r in results):.4f} · "
          f"report in {paths['report']}")
    if a.truth:
        print("Eval:", json.dumps(score(results, a.truth)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
