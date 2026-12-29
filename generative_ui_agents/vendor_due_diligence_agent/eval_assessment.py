"""Eval for vendor due diligence: the recommendation from a set of findings, and reading documents.

    python eval_assessment.py            # rules, no key needed
    python eval_assessment.py --model    # the model reader for documents (the recommendation is always code)

The mistake that matters is a green light that shouldn't be: "Approve" or "Approve with conditions"
when the answer is to wait, stop or reject. Any other recommendation keeps a person in the loop, so it
counts as "to a person"; a wrong green light counts as "wrong and unreviewed". A document the reader
refuses or can't place goes back to the reviewer too. eval/cases.jsonl is the development set;
eval/test.jsonl was written after the last rule change, is frozen, and was run once. The first
held-out set (ids h1_) found two misreads; once seen it joined the practice set, and test.jsonl
is a fresh one written after the fixes.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE / ".env")

from a2ui_kit import evals  # noqa: E402
from checks import Evidence, Vendor, assess  # noqa: E402
from intake import hold, llm_document, rule_document  # noqa: E402


def _assess(c):
    v = Vendor("x", "Case vendor", "case", **c["vendor"])
    found = []
    for f in c["findings"]:
        check, sev, flag, cond, resolved = (list(f) + ["", "", ""])[:5]
        found.append(Evidence(check, f"{check} finding", sev, "case", flag=flag, condition=cond, resolved_by=resolved))
    rec = assess(v, found, c.get("decisions", {}), c.get("complete", True))["recommendation"]
    return {"recommendation": rec, "review": not rec.startswith("Approve")}


def _doc(d):
    resolves = d.check if d.check and not d.problem else ""
    return {"resolves": resolves, "review": not resolves}


def _guarded(text, d):
    # The agent asks instead of resolving a finding when the shared check finds a word like "will" or "except".
    if d.check and not d.problem and hold(text):
        return {"resolves": "", "review": True}
    return _doc(d)


def rules(c):
    return _assess(c) if "findings" in c else _guarded(c["document"], rule_document(c["document"]))


def model(llm):
    return lambda c: _assess(c) if "findings" in c else _guarded(c["document"], llm_document(llm, c["document"]))


if __name__ == "__main__":
    evals.main(HERE, rules, model, sets=("cases.jsonl",) + tuple(s for s in ("test.jsonl", "fresh.jsonl", "fresh2.jsonl") if (HERE / "eval" / s).exists()))
