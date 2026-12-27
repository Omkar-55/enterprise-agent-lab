"""CLI: python -m catalog_agent samples/skus.csv --images samples/images --mock"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .pipeline import run
from .report import write_reports
from .vision import MockVision, default_live_backend

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="catalog_agent", description="QA, auto-fix and caption product images.")
    p.add_argument("skus", help="SKU sheet CSV (sku,title,brand,category,color,material,channel,image_file)")
    p.add_argument("--images", required=True, help="Folder with the images named in image_file")
    p.add_argument("--rules", default=str(ROOT / "rules" / "channels.json"))
    p.add_argument("--out", default="outputs/catalog_run")
    p.add_argument("--mock", action="store_true", help="Replay saved vision responses, no API key needed")
    p.add_argument("--mock-fixture", default=str(ROOT / "samples" / "mock_vision.json"))
    p.add_argument("--provider", choices=["deepseek", "openrouter", "gemini"], default=None,
                   help="Live backend (default: the first of DEEPSEEK_API_KEY, OPENROUTER_API_KEY, GEMINI_API_KEY set)")
    p.add_argument("--model", default=None,
                   help="e.g. deepseek-flash, deepseek/deepseek-v4.1-flash or google/gemini-3.5-flash-lite (openrouter)")
    p.add_argument("--workers", type=int, default=None)
    a = p.parse_args(argv)

    try:
        backend = MockVision(a.mock_fixture) if a.mock else default_live_backend(a.provider, a.model)
        s = run(a.skus, a.images, a.out, backend, a.rules, a.workers)
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    paths = write_reports(s, a.out)
    w = max(len(r.sku.sku) for r in s.results)
    for r in s.results:
        codes = ", ".join(i.code for i in r.all_issues) or "-"
        print(f"{r.sku.sku:<{w}}  {r.status:<11}  {codes}")
    c = s.counts
    print(f"\n{len(s.results)} SKUs: {c['PASS']} pass, {c['AUTO_FIXED']} auto-fixed, {c['NEEDS_HUMAN']} need a human"
          + (f"  ·  est. ${s.cost_usd:.4f} on {s.model}" if s.cost_usd is not None else ""))
    for k, v in paths.items():
        print(f"{k:<13} {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
