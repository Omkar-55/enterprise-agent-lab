"""Terminal version: shows the campaign plan, then plays one call (you are the customer).

    python cli.py --mock                  # call ACC-201 offline
    python cli.py --account ACC-205       # LLM if a key is set
    DEMO_NOW=2026-12-29T19:30:00+05:30 python cli.py --mock    # see the calling window block calls
"""

from __future__ import annotations

import argparse
import json

from dotenv import load_dotenv

load_dotenv()

from app.brains import make_brain, take_turn  # noqa: E402
from app.data import DEMO_NOW  # noqa: E402
from app.policy import can_call, plan_campaign  # noqa: E402
from app.session import CallSession  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--mock", action="store_true")
    p.add_argument("--llm", action="store_true")
    p.add_argument("--account", default="ACC-201")
    a = p.parse_args()
    brain = make_brain("mock" if a.mock else "llm" if a.llm else None)
    s = CallSession(account_id=a.account)
    print(f"Campaign plan at {DEMO_NOW:%Y-%m-%d %H:%M} IST [{brain.name} mode]")
    for r in plan_campaign(s.ledger.accounts, DEMO_NOW):
        print(f"  {'CALL ' if r['eligible'] else 'SKIP '} {r['account_id']} {r['name']:14} {r['local_time']} {r['tz']:14} {r['reason']}")
    ok, reason = can_call(s.account, DEMO_NOW)
    if not ok:
        print(f"\nNot dialling {a.account}: {reason}")
        return
    print(f"\nDialling {a.account}... you are the customer. Type 'quit' to hang up.\n")
    print("AGENT:", s.opening_line())
    while not s.ended:
        try:
            text = input("YOU:   ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text.lower() in {"quit", "exit"}:
            break
        t = take_turn(brain, s, text)
        for tc in t.tool_calls:
            print(f"   {'!' if tc.is_error else '→'} {tc.name}({json.dumps(tc.args)}) = {json.dumps(tc.result)[:150]}")
        print(f"AGENT: {t.agent}   ({t.latency_ms:.0f} ms)")
    print("\nCALL RECORD\n" + json.dumps(s.summary(), indent=2))


if __name__ == "__main__":
    main()
