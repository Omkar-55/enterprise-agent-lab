"""Terminal version of the post-visit survey caller.

    python cli.py --mock               # you play the customer for job J-5101
    python cli.py --mock --job J-5102
"""

from __future__ import annotations

import argparse
import json

from dotenv import load_dotenv

load_dotenv()

from app.brains import make_brain, take_turn  # noqa: E402
from app.policy import can_survey  # noqa: E402
from app.session import SurveyCall  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--mock", action="store_true")
    p.add_argument("--llm", action="store_true")
    p.add_argument("--job", default="J-5101")
    a = p.parse_args()
    brain = make_brain("mock" if a.mock else "llm" if a.llm else None)
    s = SurveyCall(job_id=a.job)
    ok, why = can_survey(s.contact, s.now)
    if not ok:
        raise SystemExit(f"The dialer won't place this call: {why}")
    print(f"[{brain.name}] AGENT: {s.greeting()}")
    while not s.ended:
        try:
            text = input("CUSTOMER: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text:
            t = take_turn(brain, s, text)
            print(f"AGENT: {t.agent}   ({t.latency_ms:.0f} ms)")
    print("\n" + json.dumps(s.summary(), indent=2))


if __name__ == "__main__":
    main()
