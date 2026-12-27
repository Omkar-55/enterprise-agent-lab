"""CLI: python -m shelf_agent samples/photos --planogram samples/planogram.json --mock"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .audit import audit_photo, load_planogram, score_against_truth
from .report import write_reports
from .vision import MockVision, default_live_vision

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="shelf_agent", description="Audit shelf photos against a planogram.")
    p.add_argument("photos", help="A photo or a folder of bay photos (.jpg/.png)")
    p.add_argument("--planogram", default=str(ROOT / "samples" / "planogram.json"))
    p.add_argument("--out", default="outputs/shelf_audit")
    p.add_argument("--mock", action="store_true", help="Replay saved model readings, no API key needed")
    p.add_argument("--mock-fixture", default=str(ROOT / "samples" / "mock_readings.json"))
    p.add_argument("--provider", choices=["deepseek", "openrouter"], default=None)
    p.add_argument("--model", default=None, help="e.g. deepseek-flash or deepseek/deepseek-v4.1-flash")
    p.add_argument("--truth", default=None, help="Ground-truth JSON to score findings against")
    a = p.parse_args(argv)

    src = Path(a.photos)
    photos = sorted(x for x in (src.iterdir() if src.is_dir() else [src])
                    if x.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"})
    try:
        vision = MockVision(a.mock_fixture) if a.mock else default_live_vision(a.provider, a.model)
        plan = load_planogram(a.planogram)
        results = [audit_photo(ph, plan, vision) for ph in photos]
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    paths = write_reports(results, a.out)
    for r in results:
        s = r.scores
        print(f"{r.photo.name}: OSA {s.get('osa')}  compliance {s.get('planogram_compliance')}  "
              f"price accuracy {s.get('price_accuracy')}  ·  {len(r.tasks)} task(s)")
        for t in r.tasks:
            print(f"   - {t}")
    cost = sum(r.vision.cost_usd or 0 for r in results)
    print(f"\n{len(results)} photo(s) · est. ${cost:.4f} · reports in {a.out}")
    if a.truth:
        print("Eval:", json.dumps(score_against_truth(results, a.truth)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
