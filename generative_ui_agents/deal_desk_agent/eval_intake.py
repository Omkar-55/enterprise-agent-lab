"""Eval for reading a deal request: customer, sites, users, add-ons, term, payment, discount, competitor.

    python eval_intake.py            # rules, no key needed
    python eval_intake.py --model    # the model reader from your .env, with its checks

eval/cases.jsonl holds the three demo requests; eval/heldout.jsonl was written
afterwards and never used to change the rules.
"""

import sys
from dataclasses import asdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE / ".env")

from a2ui_kit import evals  # noqa: E402
from intake import llm_ask, rule_ask  # noqa: E402


def _flat(a):
    d = asdict(a)
    d["addons"] = sorted(d["addons"])
    return d


def rules(c):
    return _flat(rule_ask(c["text"]))


def model(llm):
    return lambda c: _flat(llm_ask(llm, c["text"]))


if __name__ == "__main__":
    evals.main(HERE, rules, model)
