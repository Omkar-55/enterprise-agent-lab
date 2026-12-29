"""CLI: python -m webinar_agent samples/webinars/*.mp4 --mock"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from .publish import check_recording, load_rules, score
from .report import ts, write_reports
from .vision import MockVision, default_live_vision

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="webinar_agent", description="Make a webinar recording safe to publish.")
    p.add_argument("recordings", nargs="+")
    p.add_argument("--rules", default=str(ROOT / "rules" / "publish_rules.json"))
    p.add_argument("--out", default="outputs/webinar_publish")
    p.add_argument("--mock", action="store_true", help="Replay saved readings, no API key needed")
    p.add_argument("--mock-fixture", default=str(ROOT / "samples" / "mock_readings.json"))
    p.add_argument("--provider", choices=["deepseek", "openrouter"], default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--no-video", action="store_true", help="Skip writing the edited video")
    p.add_argument("--truth", default=None)
    a = p.parse_args(argv)
    try:
        rules = load_rules(a.rules)
        vision = MockVision(a.mock_fixture) if a.mock else default_live_vision(a.provider, a.model)
        work = tempfile.mkdtemp(prefix="webinar_")
        videos = {Path(v).stem: v for v in a.recordings}
        results = [check_recording(k, v, vision, rules, work) for k, v in videos.items()]
        paths = write_reports(results, videos, a.out, rules, render_video=not a.no_video)
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    for r in results:
        cuts = "; ".join(f"{ts(c.start)}-{ts(c.end)} {c.reason} ({c.status})" for c in r.cuts) or "no cuts"
        print(f"{r.recording}  {r.verdict:<18} {len(r.slides)} slides  {cuts}")
        print("  chapters: " + " · ".join(f"{ts(t)} {c}" for t, c in r.chapters))
    print(f"\n{sum(r.model_calls for r in results)} model calls · est. ${sum(r.cost_usd for r in results):.4f} · report in {paths['report']}")
    if a.truth:
        print("Eval:", json.dumps(score(results, a.truth)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
