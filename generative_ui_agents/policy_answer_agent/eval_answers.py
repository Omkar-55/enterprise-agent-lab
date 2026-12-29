"""Eval for the policy answer desk: which section it answers from, whether it asks for the city or routes to the
owner, and whether a known conflict is resolved to the newer policy.

    python eval_answers.py            # rules, no key needed
    python eval_answers.py --model    # the model writes the answer from the passages, with every check applied

eval/cases.jsonl is what the rules were tuned on; eval/test.jsonl was written after the rules, before they were run on it, and is never
used to change them (it was committed with the demo, so the history can't show the order). A case goes "to a person" when the desk says the policies don't cover it or that the owner
decides; those are the answers it hands on rather than gives.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE / ".env")

from a2ui_kit import evals  # noqa: E402
from answer import llm_answer, rule_answer  # noqa: E402


def _flat(a):
    return {"top": a.top, "needs": a.needs, "overrides": ", ".join(a.overridden), "review": a.needs == "owner"}


def rules(c):
    return _flat(rule_answer(c["text"]))


def model(llm):
    return lambda c: _flat(llm_answer(llm, c["text"]))


if __name__ == "__main__":
    evals.main(HERE, rules, model)
