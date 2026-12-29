"""Terminal version of the phone menu (type what the caller says).

    python cli.py                    # offline classifier
    python cli.py --classifier llm   # LLM classifier
"""

from __future__ import annotations

import argparse
import json

from dotenv import load_dotenv

load_dotenv()

from app.classifier import make_classifier  # noqa: E402
from app.router import CallState, Router, load_taxonomy  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--classifier", default=None, choices=["naive_bayes", "llm", "auto"])
    a = p.parse_args()
    tx = load_taxonomy()
    r = Router(tx, make_classifier(tx, a.classifier))
    s = CallState()
    print(f"[{r.clf.name}]  BOT: {r.greeting()}")
    while not s.ended:
        try:
            text = input("CALLER: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text:
            reply = r.handle(s, text)
            d = s.decisions[-1] if s.decisions else {}
            if d.get("ranked"):
                print("   ", ", ".join(f"{i} {c:.2f}" for i, c in d["ranked"]), "->", d["action"])
            print("BOT:", reply)
    print("\nOUTCOME:", s.outcome, "\nHANDOFF:", json.dumps(s.handoff(), indent=2))


if __name__ == "__main__":
    main()
