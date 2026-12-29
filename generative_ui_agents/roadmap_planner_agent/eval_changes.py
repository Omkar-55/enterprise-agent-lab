"""Eval for reading a product lead's changes to the roadmap.

    python eval_changes.py            # rules, no key needed
    python eval_changes.py --model    # the model reader from your .env, with its checks

The mistake that matters is a wrong change applied without anyone noticing: the wrong item pinned,
the wrong team's capacity cut. A change the reader can't make out, or a sentence naming two items,
goes back to the person ("Which one?"), so it counts as "to a person". eval/cases.jsonl is the
practice set; eval/test.jsonl was written after the last rule change, is frozen, and was run once.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE / ".env")

from a2ui_kit import evals  # noqa: E402
from intake import hold, llm_change, rule_change  # noqa: E402


def _flat(c):
    out = {"action": c.action, "review": not c.action}
    if c.action in ("pin", "drop", "unpin", "restore"):
        out["item"] = c.item
    if c.action == "capacity":
        out["team"], out["delta"] = c.team, c.delta
    if c.action == "mode":
        out["mode"] = c.mode
    return out


def _guarded(text, ch):
    # The agent asks instead of acting when the shared check finds a word that could flip the change.
    return {"action": "", "review": True} if ch.action and hold(text) else _flat(ch)


def rules(c):
    return _guarded(c["text"], rule_change(c["text"]))


def model(llm):
    return lambda c: _guarded(c["text"], llm_change(llm, c["text"]))


if __name__ == "__main__":
    evals.main(HERE, rules, model, sets=("cases.jsonl",) + tuple(s for s in ("test.jsonl", "fresh.jsonl", "fresh2.jsonl", "fresh3.jsonl") if (HERE / "eval" / s).exists()))
