"""CLI: python -m ad_agent samples/ad_A.mp4 --channel instagram_reels --mock"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .report import write_report
from .rules import check, load_rules, score_against_truth
from .video import probe
from .vision import MockVision, default_live_vision

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="ad_agent", description="Check video ads against platform and advertising rules.")
    p.add_argument("videos", nargs="+", help="One or more .mp4/.mov ads")
    p.add_argument("--channel", default="instagram_reels")
    p.add_argument("--rules", default=str(ROOT / "rules" / "fund_ad_rules.json"))
    p.add_argument("--out", default="outputs/ad_compliance")
    p.add_argument("--mock", action="store_true", help="Scripted model answers for the sample ads, no key needed")
    p.add_argument("--mock-fixture", default=str(ROOT / "samples" / "mock_scenes.json"))
    p.add_argument("--provider", choices=["deepseek", "openrouter"], default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--truth", default=None)
    a = p.parse_args(argv)
    try:
        rules = load_rules(a.rules)
        if a.channel not in rules["channels"]:
            raise ValueError(f"Unknown channel {a.channel!r}; rules define {list(rules['channels'])}")
        vision = MockVision(a.mock_fixture) if a.mock else default_live_vision(a.provider, a.model)
        reports = []
        for v in a.videos:
            meta = probe(v)
            call = vision.read(meta, rules["brand"])
            r = check(meta, call.reading, rules, a.channel)
            info = {"model": call.model, "frames_sent": call.frames_sent, "input_tokens": call.input_tokens,
                    "output_tokens": call.output_tokens, "cost_usd": call.cost_usd}
            write_report(Path(v), r, info, Path(a.out))
            reports.append(r)
            print(f"{r.video}: {r.verdict}  ({len(r.issues)} issue(s), {call.frames_sent} frames, "
                  + (f"est. ${call.cost_usd:.4f})" if call.cost_usd is not None else "cost n/a)"))
            for i in r.issues:
                print(f"   [{i.severity}] {i.rule}{'' if i.at_s is None else f' @ {i.at_s:.1f}s'}: {i.message}")
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"\nReports in {a.out}")
    if a.truth:
        print("Eval:", json.dumps(score_against_truth(reports, a.truth)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
