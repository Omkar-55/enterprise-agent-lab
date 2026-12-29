"""Eval for reading a first claim message: claim type and the fields it pre-fills.

    python eval_intake.py            # rules, no key needed
    python eval_intake.py --model    # the model reader from your .env, with its checks

eval/cases.jsonl holds the four demo messages; eval/heldout.jsonl was written
afterwards and never used to change the rules. Dates are read as if today
were 29 Dec 2026.
"""

import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE / ".env")

from a2ui_kit import evals  # noqa: E402
from planner import llm_plan, rule_plan  # noqa: E402

TODAY = date(2026, 12, 29)


def _flat(p):
    return {"claim_type": p.claim_type, **p.answers}


def rules(c):
    return _flat(rule_plan(c["text"], TODAY))


def model(llm):
    return lambda c: _flat(llm_plan(llm, c["text"], TODAY))


if __name__ == "__main__":
    evals.main(HERE, rules, model)
