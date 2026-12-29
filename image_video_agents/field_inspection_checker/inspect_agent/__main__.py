"""CLI: python -m inspect_agent samples/jobs.csv --photos samples/photos --mock"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .check import check_jobs, load_jobs, load_rules, score
from .report import write_reports
from .vision import MockVision, default_live_vision

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="inspect_agent", description="Check field job photos before a job closes.")
    p.add_argument("jobs", help="Jobs CSV")
    p.add_argument("--photos", required=True)
    p.add_argument("--rules", default=str(ROOT / "rules" / "checklists.json"))
    p.add_argument("--out", default="outputs/field_review")
    p.add_argument("--mock", action="store_true", help="Replay saved model readings, no key needed")
    p.add_argument("--mock-fixture", default=str(ROOT / "samples" / "mock_readings.json"))
    p.add_argument("--provider", choices=["deepseek", "openrouter"], default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--truth", default=None)
    a = p.parse_args(argv)
    try:
        rules = load_rules(a.rules)
        vision = MockVision(a.mock_fixture) if a.mock else default_live_vision(a.provider, a.model)
        jobs = load_jobs(a.jobs)
        results = check_jobs(jobs, a.photos, vision, rules)
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    shots = list(next(iter(rules["job_types"].values()))["required_shots"])
    paths = write_reports(results, a.photos, a.out, shots)
    for r in results:
        print(f"{r.job.job_id}  {r.verdict:<15} " + "; ".join(x.message for x in r.findings if x.level != "info"))
    print(f"\n{len(results)} jobs · est. ${sum(r.cost_usd for r in results):.4f} · {paths['summary']}")
    if a.truth:
        print("Eval:", json.dumps(score(results, a.truth)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
