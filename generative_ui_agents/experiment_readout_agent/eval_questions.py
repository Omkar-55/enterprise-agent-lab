"""Eval for reading what a product manager asks about an experiment.

    python eval_questions.py            # rules, no key needed
    python eval_questions.py --model    # the model reader from your .env, with its checks

The mistake that matters is reading out the wrong experiment, or answering "can we ship it now?"
with a plain readout instead of the peeking explanation, without anyone noticing. A question the
reader can't place gets "Which experiment?", so it counts as "to a person". eval/cases.jsonl is the
practice set; eval/test.jsonl was written after the last rule change, is frozen, and was run once.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE / ".env")

from a2ui_kit import evals  # noqa: E402
from intake import llm_ask, rule_ask  # noqa: E402


def _flat(a):
    return {"experiment": a.experiment, "intent": a.intent, "review": not a.intent}


def rules(c):
    return _flat(rule_ask(c["text"]))


def model(llm):
    return lambda c: _flat(llm_ask(llm, c["text"]))


if __name__ == "__main__":
    evals.main(HERE, rules, model, sets=("cases.jsonl",) + tuple(s for s in ("test.jsonl", "fresh.jsonl") if (HERE / "eval" / s).exists()))
