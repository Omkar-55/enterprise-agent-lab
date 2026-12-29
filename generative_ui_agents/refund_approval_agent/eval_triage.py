"""Eval for reading customer messages: order id, issue, pieces affected, what they want.

    python eval_triage.py            # rules, no key needed
    python eval_triage.py --model    # the model reader from your .env

eval/cases.jsonl is the development set (the demo inbox plus one); eval/heldout.jsonl
was written afterwards and never used to change the rules.
"""

import sys
from dataclasses import asdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE / ".env")

from a2ui_kit import evals  # noqa: E402
from triage import llm_triage, rule_triage  # noqa: E402


def rules(c):
    return asdict(rule_triage(c["text"]))


def model(llm):
    return lambda c: asdict(llm_triage(llm, c["text"]))


if __name__ == "__main__":
    evals.main(HERE, rules, model)
