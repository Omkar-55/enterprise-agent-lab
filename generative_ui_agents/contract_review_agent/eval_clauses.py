"""Eval for reading playbook terms from contract clauses (payment days, notice periods, caps...).

    python eval_clauses.py            # rules, no key needed
    python eval_clauses.py --model    # the model reader from your .env, with the evidence check

eval/cases.jsonl is this demo's contract (what the rules were written for);
eval/heldout.jsonl rewords each kind of clause the way other contracts do and
was never used to change the rules. With the model, a value whose evidence
quote isn't in the clause is dropped, so it counts as a miss.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE / ".env")

from a2ui_kit import evals  # noqa: E402
from extract import llm_params, rule_params  # noqa: E402


def rules(c):
    return rule_params(c["clause"], c["text"])


def model(llm):
    return lambda c: llm_params(llm, c["clause"], c["text"])[0]


if __name__ == "__main__":
    evals.main(HERE, rules, model)
