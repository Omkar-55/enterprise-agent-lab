"""CLI: python -m returns_agent samples/returns.csv --photos samples/photos --catalog samples/catalog --mock"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .grading import grade_returns, load_policy, load_products, load_returns, score
from .report import write_reports
from .vision import MockVision, default_live_vision

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="returns_agent", description="Grade returns from customer photos.")
    p.add_argument("returns", help="Returns CSV (return_id,order_id,sku,order_date,reason,return_date,photos)")
    p.add_argument("--photos", required=True, help="Folder with the customer photos named in the CSV")
    p.add_argument("--catalog", default=str(ROOT / "samples" / "catalog"), help="Folder of catalog images, named <sku>.jpg")
    p.add_argument("--products", default=str(ROOT / "samples" / "products.csv"))
    p.add_argument("--policy", default=str(ROOT / "rules" / "returns_policy.json"))
    p.add_argument("--out", default="outputs/returns_run")
    p.add_argument("--mock", action="store_true", help="Replay saved model assessments, no API key needed")
    p.add_argument("--mock-fixture", default=str(ROOT / "samples" / "mock_assessments.json"))
    p.add_argument("--provider", choices=["deepseek", "openrouter"], default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--truth", default=None, help="Ground-truth JSON to score against")
    a = p.parse_args(argv)
    try:
        vision = MockVision(a.mock_fixture) if a.mock else default_live_vision(a.provider, a.model)
        results = grade_returns(load_returns(a.returns), load_products(a.products), a.photos, a.catalog, vision,
                                load_policy(a.policy))
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    paths = write_reports(results, a.photos, a.out)
    for r in results:
        print(f"{r.ret.return_id}  {r.decision:<17}  grade {r.grade}  {r.headline}")
    print(f"\n{len(results)} returns · est. ${sum(r.cost_usd for r in results):.4f} · notes in {paths['notes']}")
    if a.truth:
        print("Eval:", json.dumps(score(results, a.truth)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
