"""Eval for reading playbook terms from contract clauses (payment days, notice periods, caps...).

    python eval_clauses.py            # rules, no key needed
    python eval_clauses.py --model    # the model reader from your .env, with the evidence check

eval/cases.jsonl is this demo's contract (what the rules were written for);
eval/test.jsonl rewords each kind of clause the way other contracts do; it is
frozen and never used to change the rules. A clause the reader can't read with
confidence goes to a lawyer ("review"). With the model, a value whose evidence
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
    p = rule_params(c["clause"], c["text"])
    return {**p, "review": bool(p.get("_review"))}


def model(llm):
    def predict(c):
        p, dropped = llm_params(llm, c["clause"], c["text"])
        missing = [k for k in c["expect"] if p.get(k) is None and c["expect"][k] is not None]
        return {**p, "review": bool(dropped or p.get("_review") or missing)}
    return predict


if __name__ == "__main__":
    evals.main(HERE, rules, model, sets=("cases.jsonl", "test.jsonl", "unseen.jsonl"))
