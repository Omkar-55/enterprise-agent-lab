"""Terminal version of the clinic appointment line.

    python cli.py --mock
"""

from __future__ import annotations

import argparse
import json

from dotenv import load_dotenv

load_dotenv()

from app.brains import make_brain, take_turn  # noqa: E402
from app.session import ClinicCall  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--mock", action="store_true")
    p.add_argument("--llm", action="store_true")
    p.add_argument("--caller", default="9900033011", help="caller ID; 9900033011 is the Kumar family")
    a = p.parse_args()
    brain = make_brain("mock" if a.mock else "llm" if a.llm else None)
    s = ClinicCall(caller_id=a.caller)
    print(f"[{brain.name}] AGENT: {s.greeting()}")
    while not s.ended:
        try:
            text = input("CALLER: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text:
            t = take_turn(brain, s, text)
            print(f"AGENT: {t.agent}   ({t.latency_ms:.0f} ms)")
    print("\n" + json.dumps(s.summary(), indent=2))


if __name__ == "__main__":
    main()
