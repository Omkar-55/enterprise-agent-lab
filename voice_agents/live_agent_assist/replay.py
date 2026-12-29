"""Replay a recorded call in the terminal and watch the prompts appear.

    python replay.py                       # list calls
    python replay.py bill_dispute_complaint
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

from app.engine import AssistEngine, AssistState
from app.summary import template_summary, wrap_up

ROOT = Path(__file__).parent


def main() -> None:
    calls = {c["id"]: c for c in (yaml.safe_load(f.read_text()) for f in [*sorted((ROOT / "calls").rglob("*.yaml")), *sorted((ROOT / "calls_hard").glob("*.yaml"))])}
    if len(sys.argv) < 2 or sys.argv[1] not in calls:
        print("Calls:\n  " + "\n  ".join(f"{k:32} {v['title']}" for k, v in calls.items()))
        return
    eng, s = AssistEngine(), AssistState()
    for speaker, text, t in calls[sys.argv[1]]["turns"]:
        events = eng.on_utterance(s, speaker, text, t)
        print(f"[{t:>4}s] {speaker.upper():8} {s.transcript[-1]['text']}")
        for e in events:
            if e.type != "checklist":
                cards = "".join(f"\n{'':22}  > {c['id']} {c['title']}" for c in e.data.get("cards", []))
                print(f"{'':16}  ** {e.type}: {e.text}{cards}")
    w = wrap_up(s)
    print(f"\nWrap-up {w['wrap_code']}: {template_summary(s)}")
    for x in w["follow_ups"]:
        print(f"  still to do: {x}")


if __name__ == "__main__":
    main()
