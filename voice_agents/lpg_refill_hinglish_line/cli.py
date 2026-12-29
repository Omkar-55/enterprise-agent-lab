"""Terminal version of the refill line. Type Hindi (Devanagari or Roman), English, or a mix.

    python cli.py --mock                      # calling from Sunita's registered mobile
    python cli.py --mock --caller 9876501205  # Farida, whose cylinder is out for delivery
    python cli.py --mock --unknown            # a number not on file
"""

from __future__ import annotations

import argparse
import json

from dotenv import load_dotenv

load_dotenv()

from app.brains import make_brain, take_turn  # noqa: E402
from app.session import RefillCall  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--mock", action="store_true")
    p.add_argument("--llm", action="store_true")
    p.add_argument("--caller", default="9876501201")
    p.add_argument("--unknown", action="store_true")
    a = p.parse_args()
    brain = make_brain("mock" if a.mock else "llm" if a.llm else None)
    s = RefillCall(caller_id=None if a.unknown else a.caller)
    print(f"[{brain.name}] AGENT: {s.greeting()}")
    while not s.ended:
        try:
            text = input("CALLER: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text:
            t = take_turn(brain, s, text)
            print(f"   (heard as: {t.heard_as})\nAGENT: {t.agent}   ({t.latency_ms:.0f} ms)")
    print("\n" + json.dumps(s.summary(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
