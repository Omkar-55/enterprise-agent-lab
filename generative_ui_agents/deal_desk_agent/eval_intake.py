"""Eval for reading a deal request: customer, sites, users, add-ons, term, payment, discount, competitor.

    python eval_intake.py            # rules, no key needed
    python eval_intake.py --model    # the model reader from your .env, with its checks

eval/cases.jsonl is the development set; eval/test.jsonl is frozen; eval/unseen.jsonl
was written after the last rule change and run once.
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
    d = asdict(a)  # includes "review": something said couldn't be read
    d["addons"] = sorted(d["addons"])
    return d


def rules(c):
    return _flat(rule_ask(c["text"]))


def model(llm):
    return lambda c: _flat(llm_ask(llm, c["text"]))


if __name__ == "__main__":
    evals.main(HERE, rules, model, sets=("cases.jsonl", "test.jsonl", "unseen.jsonl"))
