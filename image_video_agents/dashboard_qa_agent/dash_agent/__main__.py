"""CLI: python -m dash_agent samples/dashboards.csv --screens samples/screens --mock"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .qa import load_dashboards, load_rules, qa_batch, score
from .report import write_reports
from .vision import MockVision, default_live_vision

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="dash_agent", description="QA dashboard screenshots against source data.")
    p.add_argument("dashboards", help="CSV: dashboard_id,image,expected_period,source,previous_source "
                                      "(source paths relative to the CSV's folder)")
    p.add_argument("--screens", required=True, help="Folder with the screenshots")
    p.add_argument("--rules", default=str(ROOT / "rules" / "qa_rules.json"))
    p.add_argument("--out", default="outputs/dashboard_qa")
    p.add_argument("--mock", action="store_true", help="Replay saved readings, no API key needed")
    p.add_argument("--mock-fixture", default=str(ROOT / "samples" / "mock_readings.json"))
    p.add_argument("--provider", choices=["deepseek", "openrouter"], default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--truth", default=None, help="Ground-truth JSON to score against")
    a = p.parse_args(argv)
    try:
        vision = MockVision(a.mock_fixture) if a.mock else default_live_vision(a.provider, a.model)
        results = qa_batch(load_dashboards(a.dashboards), a.screens, Path(a.dashboards).parent, vision,
                           load_rules(a.rules))
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    paths = write_reports(results, a.screens, a.out)
    for r in results:
        print(f"{r.dash.dashboard_id}  {r.route:<5}  {r.headline}")
    print(f"\n{len(results)} dashboards · est. ${sum(r.cost_usd for r in results):.4f} · note in {paths['notes']}")
    if a.truth:
        print("Eval:", json.dumps(score(results, a.truth)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
