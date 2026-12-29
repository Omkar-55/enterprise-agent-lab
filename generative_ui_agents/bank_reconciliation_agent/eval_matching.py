"""Eval for the reconciliation: how single statement lines are matched, and how corrections are read.

    python eval_matching.py            # rules, no key needed
    python eval_matching.py --model    # the model reader for corrections (matching is always code)

A line that becomes an exception goes to a person, so for matching cases "to a person" means
an exception and "wrong and unreviewed" means a wrong automatic match: money posted against the
wrong invoice with nobody looking. A correction the reader can't make out also goes back to the
controller. eval/cases.jsonl is the development set; eval/test.jsonl was written after the last
rule change, is frozen, and was run once.
"""

import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE / ".env")

from a2ui_kit import evals  # noqa: E402
from intake import llm_correction, rule_correction, hold  # noqa: E402
from recon import Bank, Ledger, Rules, data, match_line  # noqa: E402

NARR = [b.narration for b in data()[1]]


def _match(c):
    d, narr, amt = c["line"]
    line = Bank("X", date.fromisoformat(d), narr, amt)
    open_ = {i: Ledger(i, v, a, date.fromisoformat(due)) for i, v, a, due in c["ledger"]}
    today = [(date.fromisoformat(x[0]), x[1], x[2]) for x in c.get("matched_today", [])]
    o = match_line(line, open_, today, Rules(**c.get("rules", {})))
    return {"status": o.status, "kind": o.kind, "ledger": o.ledger, "review": o.status == "exception"}


def _corr(c, read):
    corr = read(c)
    if corr.kind and hold(c["correction"]):
        # The agent asks instead of changing a rule when the shared check finds a word that could flip it.
        return {"kind": "", "review": True}
    r = asdict(corr)
    # The agent asks the controller again whenever a correction is incomplete, so those go back to a person.
    r["review"] = (not r["kind"] or (r["kind"] == "tolerance" and r["amount"] is None)
                   or (r["kind"] == "exclude" and not r["keyword"])
                   or (r["kind"] == "alias" and not (r["bank_name"] and r["vendor"])))
    return r


def rules(c):
    if "line" in c:
        return _match(c)
    return _corr(c, lambda x: rule_correction(x["correction"], NARR))


def model(llm):
    return lambda c: _match(c) if "line" in c else _corr(c, lambda x: llm_correction(llm, x["correction"], NARR))


if __name__ == "__main__":
    evals.main(HERE, rules, model, sets=("cases.jsonl",) + tuple(s for s in ("test.jsonl", "fresh.jsonl", "fresh2.jsonl") if (HERE / "eval" / s).exists()))
