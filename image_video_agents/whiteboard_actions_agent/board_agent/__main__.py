"""CLI: python -m board_agent samples/retro_board.jpg --team samples/team.csv --meeting-date 2026-12-22 --mock"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from .actions import load_rules, load_team, process_board, score
from .report import ask, write_reports
from .vision import MockVision, default_live_vision

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="board_agent", description="Whiteboard photo to owned, dated action items.")
    p.add_argument("photo", help="Photo of the board")
    p.add_argument("--team", required=True, help="Team CSV (name,initials,email,aliases)")
    p.add_argument("--meeting-date", default=str(date.today()), help="YYYY-MM-DD, for 'Fri' and 'next week'")
    p.add_argument("--rules", default=str(ROOT / "rules" / "board_rules.json"))
    p.add_argument("--out", default="outputs/board")
    p.add_argument("--mock", action="store_true", help="Replay a saved reading, no API key needed")
    p.add_argument("--mock-fixture", default=str(ROOT / "samples" / "mock_readings.json"))
    p.add_argument("--provider", choices=["deepseek", "openrouter"], default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--truth", default=None, help="Ground-truth JSON to score against")
    a = p.parse_args(argv)
    try:
        meeting = date.fromisoformat(a.meeting_date)
        vision = MockVision(a.mock_fixture) if a.mock else default_live_vision(a.provider, a.model)
        res = process_board(a.photo, load_team(a.team), meeting, vision, load_rules(a.rules))
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    paths = write_reports(res, a.photo, meeting, a.out)
    for it in res.actions:
        who = it.owner.name if it.owner else "-"
        due = it.due.isoformat() if it.due else "-"
        print(f"{it.item_id}  {it.status:<16} {who:<14} {due:<11} {it.summary}  {ask(it)}")
    for fl in res.flags:
        print(f"\n⚠ Check before sending: {fl}")
    if res.unread:
        print(f"\n⚠ {len(res.unread)} note(s) not read: " + ", ".join(f"{c} at {b.box[:2]}" for c, b in res.unread))
    print(f"\nCoverage (read / on the board): " + ", ".join(f"{c} {r}/{s}" for c, (r, s) in res.coverage.items()))
    print(f"est. ${res.cost_usd:.4f} · summary in {paths['summary']}")
    if a.truth:
        print("Eval:", json.dumps(score(res, a.truth)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
