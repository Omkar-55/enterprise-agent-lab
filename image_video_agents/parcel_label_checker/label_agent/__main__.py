"""CLI: python -m label_agent samples/manifest.csv --photos samples/photos --mock"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .dispatch import check_batch, load_manifest, load_rules, score
from .report import write_reports
from .vision import MockVision, default_live_vision

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="label_agent", description="Check parcel label photos before carrier pickup.")
    p.add_argument("manifest", help="Dispatch manifest CSV (parcel_id,order_id,awb,ship_to_name,city,pincode,"
                                    "contents,contains_lithium,fragile,scale_kg,photo)")
    p.add_argument("--photos", required=True, help="Folder with one label photo per parcel")
    p.add_argument("--rules", default=str(ROOT / "rules" / "dispatch_rules.json"))
    p.add_argument("--out", default="outputs/label_check")
    p.add_argument("--mock", action="store_true", help="Replay saved label readings, no API key needed")
    p.add_argument("--mock-fixture", default=str(ROOT / "samples" / "mock_readings.json"))
    p.add_argument("--provider", choices=["deepseek", "openrouter"], default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--truth", default=None, help="Ground-truth routes JSON to score against")
    a = p.parse_args(argv)
    try:
        vision = MockVision(a.mock_fixture) if a.mock else default_live_vision(a.provider, a.model)
        results = check_batch(load_manifest(a.manifest), a.photos, vision, load_rules(a.rules))
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    paths = write_reports(results, a.photos, a.out)
    for r in results:
        print(f"{r.parcel.parcel_id}  {r.route:<8}  {r.headline}")
    print(f"\n{len(results)} parcels · est. ${sum(r.cost_usd for r in results):.4f} · checklist in {paths['notes']}")
    if a.truth:
        print("Eval:", json.dumps(score(results, a.truth)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
