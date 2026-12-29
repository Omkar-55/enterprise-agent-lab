"""Measure how well quotes are read, field by field, against labelled examples.

    python eval_extraction.py              # the regex reader (no key needed)
    python eval_extraction.py --model      # the model reader, from .env (LLM_PROVIDER / OPENROUTER_API_KEY)

Each line of eval/quotes.jsonl is a quote text and the fields a buyer would
write down from it. A quote passes when every field matches. The model run
includes the grounding check, so a dropped field counts as a miss.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE / ".env")

from extract import llm_extract, rule_extract  # noqa: E402
from procurement import TODAY  # noqa: E402

FIELDS = ["unit_price", "total_price", "currency", "gst_included", "ram_gb", "warranty_years", "delivery_days",
          "advance_pct", "credit_days", "valid_until"]


def load(name: str = "quotes.jsonl"):
    return [json.loads(line) for line in (HERE / "eval" / name).read_text().splitlines() if line.strip()]


def value(q, f):
    v = getattr(q, f)
    return v.isoformat() if hasattr(v, "isoformat") else v


def run(reader, name: str = "quotes.jsonl") -> dict:
    rows = load(name)
    field_hits = {f: 0 for f in FIELDS}
    passed, misses = 0, []
    for r in rows:
        q = reader(r["text"])
        wrong = [f for f in FIELDS if value(q, f) != r["expect"][f]]
        for f in FIELDS:
            field_hits[f] += f not in wrong
        passed += not wrong
        if wrong:
            misses.append((r["id"], {f: (value(q, f), r["expect"][f]) for f in wrong}))
    n = len(rows)
    return {"n": n, "passed": passed, "field_acc": {f: field_hits[f] / n for f in FIELDS}, "misses": misses}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", action="store_true", help="the model reader from .env")
    ap.add_argument("--compare", action="store_true", help="rules and model side by side")
    args = ap.parse_args()
    readers = [("rules", lambda t: rule_extract("eval", t, TODAY))]
    if args.model or args.compare:
        from a2ui_kit.llm import get_llm
        llm = get_llm()
        if llm.is_mock:
            raise SystemExit("No model configured. Put OPENROUTER_API_KEY or DEEPSEEK_API_KEY in .env "
                             "(see .env.example), then run this again.")
        model = (f"model ({llm.provider} / {llm.model})", lambda t: llm_extract(llm, "eval", t, TODAY))
        readers = [readers[0], model] if args.compare else [model]
    # quotes.jsonl is the development set the rules were written against; heldout.jsonl was written
    # afterwards and never used to change the rules, so it's the honest number.
    for name in ("quotes.jsonl", "heldout.jsonl"):
        for label, reader in readers:
            res = run(reader, name)
            print(f"[{label}] {name}: {res['passed']} of {res['n']} quotes fully correct "
                  f"({res['passed'] / res['n']:.0%}); fields {sum(res['field_acc'].values()) / len(FIELDS):.0%}")
            for qid, wrong in res["misses"]:
                print(f"  miss {qid}: " + "; ".join(f"{f} got {g!r}, expected {e!r}" for f, (g, e) in wrong.items()))


if __name__ == "__main__":
    main()
