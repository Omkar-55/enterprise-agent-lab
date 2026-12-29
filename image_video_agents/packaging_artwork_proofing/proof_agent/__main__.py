"""CLI: python -m proof_agent samples/artwork/proof_*.png --previous samples/artwork/v1_approved.png --deck samples/copy_deck.json --mock"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .proof import load_json, proof_all, score
from .report import write_reports
from .vision import MockVision, default_live_vision

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="proof_agent", description="Proof packaging artwork before it goes to print.")
    p.add_argument("artworks", nargs="+", help="Artwork proofs (PNG)")
    p.add_argument("--deck", required=True, help="Approved copy deck JSON, with the change request")
    p.add_argument("--previous", default=None, help="Last approved artwork, for the pixel diff")
    p.add_argument("--rules", default=str(ROOT / "rules" / "proof_rules.json"))
    p.add_argument("--out", default="outputs/proof")
    p.add_argument("--mock", action="store_true", help="Replay saved readings, no API key needed")
    p.add_argument("--mock-fixture", default=str(ROOT / "samples" / "mock_readings.json"))
    p.add_argument("--provider", choices=["deepseek", "openrouter"], default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--truth", default=None)
    a = p.parse_args(argv)
    try:
        deck, rules = load_json(a.deck), load_json(a.rules)
        vision = MockVision(a.mock_fixture) if a.mock else default_live_vision(a.provider, a.model)
        arts = [Path(x) for x in a.artworks]
        results = proof_all(arts, Path(a.previous) if a.previous else None, deck, rules, vision)
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    paths = write_reports(results, arts[0].parent, deck, a.out)
    for r in results:
        first = r.findings[0].message if r.findings else "matches the deck; only approved areas changed"
        print(f"{r.name}  {r.decision:<16}  {len(r.findings)} finding(s)  {first}")
    print(f"\nest. ${sum(r.cost_usd for r in results):.4f} · report in {paths['report']}")
    if a.truth:
        print("Eval:", json.dumps(score(results, a.truth)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
