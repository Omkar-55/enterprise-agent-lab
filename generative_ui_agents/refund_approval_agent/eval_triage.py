"""Eval for reading customer messages: order id, issue, pieces affected, what they want.

    python eval_triage.py            # rules, no key needed
    python eval_triage.py --model    # the model reader from your .env

eval/cases.jsonl is the development set the rules are improved against; eval/test.jsonl
is frozen and never used to change them. A message the reader isn't sure about is
sent to a person ("review"), and the eval counts wrong readings that weren't.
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
    return asdict(rule_triage(c["text"]))  # includes "review": the reader wasn't sure


def model(llm):
    return lambda c: asdict(llm_triage(llm, c["text"]))


if __name__ == "__main__":
    evals.main(HERE, rules, model, sets=("cases.jsonl", "test.jsonl", "unseen.jsonl"))
