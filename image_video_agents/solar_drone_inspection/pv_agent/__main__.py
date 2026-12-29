"""CLI: python -m pv_agent samples/flights/*.mp4 --mock"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from .inspect import inspect_flight, load_rules, score
from .report import LABEL, write_reports
from .vision import MockVision, default_live_vision

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="pv_agent", description="Find solar panel faults in thermal drone flights.")
    p.add_argument("flights", nargs="+")
    p.add_argument("--rules", default=str(ROOT / "rules" / "inspection_rules.json"))
    p.add_argument("--out", default="outputs/solar_inspection")
    p.add_argument("--mock", action="store_true", help="Replay saved readings, no API key needed")
    p.add_argument("--mock-fixture", default=str(ROOT / "samples" / "mock_readings.json"))
    p.add_argument("--provider", choices=["deepseek", "openrouter"], default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--truth", default=None)
    a = p.parse_args(argv)
    try:
        rules = load_rules(a.rules)
        vision = MockVision(a.mock_fixture) if a.mock else default_live_vision(a.provider, a.model)
        work = tempfile.mkdtemp(prefix="pv_")
        results = [inspect_flight(Path(f).stem, f, vision, rules, work) for f in a.flights]
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    paths = write_reports(results, a.out, rules)
    for r in results:
        found = "; ".join(f"{', '.join(x.members or [x.pid])} {LABEL[x.kind]} +{x.delta_c:.0f}°C {x.severity} ({x.status})"
                          for x in r.anomalies) or "no findings"
        print(f"{r.flight}  {len(r.panels)} panels  {'valid' if r.valid else 'PROVISIONAL'}  {found}")
        for w in r.warnings:
            print(f"  warning: {w}")
    print(f"\n{sum(r.model_calls for r in results)} model calls · est. ${sum(r.cost_usd for r in results):.4f} · report in {paths['report']}")
    if a.truth:
        print("Eval:", json.dumps(score(results, a.truth)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
