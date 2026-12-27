"""Terminal version of the floor assistant (typed text stands in for speech).

    python cli.py --mock            # offline
    python cli.py --worker W22      # LLM if a key is set
"""

from __future__ import annotations

import argparse
import json

from dotenv import load_dotenv

load_dotenv()

from app.brains import make_brain, take_turn  # noqa: E402
from app.data import WORKERS  # noqa: E402
from app.session import ShiftSession, greeting  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--mock", action="store_true")
    p.add_argument("--llm", action="store_true")
    p.add_argument("--worker", default="W17", choices=sorted(WORKERS))
    a = p.parse_args()
    brain = make_brain("mock" if a.mock else "llm" if a.llm else None)
    s = ShiftSession(worker_id=a.worker)
    print(f"[{brain.name} mode] worker {a.worker}. Type 'quit' to end the shift.\n")
    print("ASSISTANT:", greeting(WORKERS[a.worker]))
    while True:
        try:
            text = input("YOU:       ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text.lower() in {"quit", "exit"}:
            break
        t = take_turn(brain, s, text)
        for tc in t.tool_calls:
            print(f"   {'!' if tc.is_error else '→'} {tc.name}({json.dumps(tc.args)}) = {json.dumps(tc.result)[:150]}")
        print(f"ASSISTANT: {t.agent}   ({t.latency_ms:.0f} ms)")
    print("\nSHIFT LOG\n" + json.dumps(s.summary(), indent=2))


if __name__ == "__main__":
    main()
