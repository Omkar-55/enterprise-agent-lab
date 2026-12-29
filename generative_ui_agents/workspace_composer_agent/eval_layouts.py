"""Measure how well a model writes valid A2UI, before you let it near users.

    python eval_layouts.py                 # uses LLM_PROVIDER / OPENROUTER_API_KEY from .env
    python eval_layouts.py --out results.csv

For each request in prompts.txt it runs the full compose loop and records
first-pass validity, validity after repair, number of attempts and which gate
failed. In mock mode it replays the recorded drafts (a smoke test only).
"""

from __future__ import annotations

import argparse
import csv
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE / ".env")

from a2ui_kit.llm import get_llm  # noqa: E402
from a2ui_kit.validator import SurfaceValidator  # noqa: E402
from composer import compose  # noqa: E402
from datasets import snapshot  # noqa: E402


def gate(error: str) -> str:
    if "data model" in error:
        return "binding"
    if "allowed action" in error or "function-call action" in error:
        return "action"
    if "Could not read" in error:
        return "parse"
    if "markup" in error or "a link" in error or "data images" in error:
        return "content"
    if "types " in error and "from the data" in error:
        return "typed figure"
    if "the limit is" in error or "inputs may only" in error or "ready-made chart" in error:
        return "shape"
    if "exports" in error:
        return "action"
    return "catalog"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompts", default=str(HERE / "prompts.txt"))
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    llm = get_llm()
    prompts = [p.strip() for p in Path(args.prompts).read_text().splitlines() if p.strip() and not p.startswith("#")]
    rows, gates = [], Counter()
    for i, prompt in enumerate(prompts, 1):
        started = time.monotonic()
        comp = compose(prompt, llm, snapshot(), f"eval-{i}", SurfaceValidator())
        for a in comp.attempts:
            for e in a.errors:
                gates[gate(e)] += 1
        rows.append({"prompt": prompt, "first_pass": comp.first_pass, "valid_after_repair": comp.valid,
                     "attempts": len(comp.attempts), "fallback": comp.source == "fallback",
                     "seconds": round(time.monotonic() - started, 1),
                     "first_errors": " | ".join(comp.attempts[0].errors[:3]) if comp.attempts else ""})
        mark = "✅" if comp.first_pass else ("🔧" if comp.valid else "❌")
        print(f"{mark} {i:>2}. attempts={len(comp.attempts)}  {prompt[:70]}")
    n = len(rows) or 1
    print(f"\nModel: {llm.provider} · {llm.model}  ({len(rows)} requests)")
    print(f"First-pass valid:     {sum(r['first_pass'] for r in rows) / n:.0%}")
    print(f"Valid after repair:   {sum(r['valid_after_repair'] for r in rows) / n:.0%}")
    print(f"Fell back to default: {sum(r['fallback'] for r in rows) / n:.0%}")
    print(f"Avg attempts:         {sum(r['attempts'] for r in rows) / n:.2f}")
    print("Rejections by gate:   " + (", ".join(f"{k} {v}" for k, v in gates.most_common()) or "none"))
    if args.out:
        with open(args.out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
