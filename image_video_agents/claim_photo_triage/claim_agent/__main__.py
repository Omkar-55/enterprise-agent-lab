"""CLI: python -m claim_agent samples/claims.csv --photos samples/photos --mock"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .report import write_reports
from .triage import load_claims, load_rules, score_routes, triage
from .vision import MockVision, default_live_vision

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="claim_agent", description="Triage motor claim photos.")
    p.add_argument("claims", help="Claims CSV (claim_id,policy_id,incident_date,vehicle_color,claimed_parts,claimed_amount,photos)")
    p.add_argument("--photos", required=True, help="Folder with the photos named in the CSV")
    p.add_argument("--rules", default=str(ROOT / "rules" / "repair_costs.json"))
    p.add_argument("--out", default="outputs/claim_triage")
    p.add_argument("--mock", action="store_true", help="Replay saved model assessments, no API key needed")
    p.add_argument("--mock-fixture", default=str(ROOT / "samples" / "mock_assessments.json"))
    p.add_argument("--provider", choices=["deepseek", "openrouter"], default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--truth", default=None, help="Ground-truth routes JSON to score against")
    a = p.parse_args(argv)
    try:
        vision = MockVision(a.mock_fixture) if a.mock else default_live_vision(a.provider, a.model)
        results = triage(load_claims(a.claims), a.photos, vision, load_rules(a.rules))
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    paths = write_reports(results, a.photos, a.out)
    for r in results:
        print(f"{r.claim.claim_id}  {r.route:<15}  {r.reasons[0] if r.reasons else ''}")
    print(f"\n{len(results)} claims · est. ${sum(r.cost_usd for r in results):.4f} · notes in {paths['notes']}")
    if a.truth:
        print("Eval:", json.dumps(score_routes(results, a.truth)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
