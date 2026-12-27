"""Talk to the agent in your terminal (typed text stands in for speech).

    python cli.py            # LLM if a key is set, otherwise offline mode
    python cli.py --mock     # force offline mode
"""

from __future__ import annotations

import argparse
import json

from dotenv import load_dotenv

load_dotenv()

from app.brains import make_brain, take_turn  # noqa: E402
from app.data import sample_order_ids  # noqa: E402
from app.session import GREETING, CallSession  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--mock", action="store_true", help="use the offline rule-based brain")
    p.add_argument("--llm", action="store_true", help="force the LLM brain (OpenRouter / DeepSeek)")
    args = p.parse_args()
    brain = make_brain("mock" if args.mock else "llm" if args.llm else None)
    session = CallSession()
    print(f"[{brain.name} mode] sample orders: {', '.join(sample_order_ids())} (see README for phone digits)")
    print("Type 'quit' to end the call and print the call summary.\n")
    print(f"AGENT: {GREETING}")
    while not session.ended:
        try:
            text = input("YOU:   ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text.lower() in {"quit", "exit"}:
            break
        turn = take_turn(brain, session, text)
        for tc in turn.tool_calls:
            flag = "!" if tc.is_error else "→"
            print(f"   {flag} {tc.name}({json.dumps(tc.args)}) = {json.dumps(tc.result)[:160]}")
        print(f"AGENT: {turn.agent}   ({turn.latency_ms:.0f} ms)")
    print("\nCALL SUMMARY\n" + json.dumps(session.summary(), indent=2))


if __name__ == "__main__":
    main()
