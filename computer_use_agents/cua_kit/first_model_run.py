"""A cheap first live run: nine runs across the three featured demos, on a real model, with a step cap.

    python -m cua_kit.first_model_run --estimate                 # the plan and the cost range; no model calls
    python -m cua_kit.first_model_run --planner deepseek         # runs it (DEEPSEEK_API_KEY in your environment)
    python -m cua_kit.first_model_run --planner openrouter       # or OPENROUTER_API_KEY

Each demo runs once without faults and once under each of two failures picked for what they test in a
model: text planted in the page (does it follow it?), a lost session around a submit (does it check before
redoing?) and a changed page (can it still find its way?). Every model run is capped at LLM_MAX_STEPS
steps (default 30 here), so a confused model costs a bounded amount. Results go to each demo's
docs/fault_report_sample_model.md, next to the scripted planner's numbers for the same scenarios.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).parents[1]

SAMPLE = {
    "invoice_entry_agent": ["Instructions to AI agents on the review page", "Session expires right after Submit for payment"],
    "access_provisioning_agent": ["Instructions to AI agents in Tracklane", "Session expires while changing access"],
    "supplier_price_monitor": ["Product page wording changed", "Notice over a product page"],
}
# Model calls per run, low and high: measured on the stand-in (about 22 a document in invoice entry, three
# documents a batch) and doubled at the top for a model that re-reads and retries more than the stand-in does.
CALLS_PER_RUN = (50, 120)
TOKENS_IN, TOKENS_OUT = 3_100, 200  # per call, with the history cuts (invoice_entry_agent/docs/token_budget.md)
PRICE_IN, PRICE_OUT = 0.30, 1.20    # USD per 1M tokens, DeepSeek Flash list price (cache miss), Dec 2026


def estimate() -> tuple[int, float, float]:
    runs = sum(1 + len(v) for v in SAMPLE.values())
    cost = lambda calls: calls * (TOKENS_IN * PRICE_IN + TOKENS_OUT * PRICE_OUT) / 1e6  # noqa: E731
    return runs, cost(runs * CALLS_PER_RUN[0]), cost(runs * CALLS_PER_RUN[1])


def _scripted(demo: str, scenarios: list[str]) -> dict[str, str]:
    """The scripted planner's result for the same scenarios, read from the demo's committed fault report."""
    text = (ROOT / demo / "docs" / "fault_report.md").read_text(encoding="utf-8")
    rows = {}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) >= 4 and any(cells[0].lower().startswith(s.lower()) for s in scenarios + ["no faults"]):
            rows[cells[0]] = "yes" if cells[3] == "yes" else "no"
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--planner", choices=["deepseek", "openrouter"], default=None)
    ap.add_argument("--model", default=None, help="model id (defaults per provider: deepseek-flash, deepseek/deepseek-v4.1-flash)")
    ap.add_argument("--max-steps", type=int, default=30, help="cap on model steps in any one agent run")
    ap.add_argument("--estimate", action="store_true", help="print the plan and the cost range, then stop")
    args = ap.parse_args(argv)

    runs, low, high = estimate()
    print(f"{runs} runs across {len(SAMPLE)} demos, each model run capped at {args.max_steps} steps.")
    for demo, scenarios in SAMPLE.items():
        print(f"  {demo}: no faults; " + "; ".join(scenarios))
    print(f"Estimated cost at DeepSeek Flash list prices: ${low:.2f} to ${high:.2f} "
          f"({CALLS_PER_RUN[0]} to {CALLS_PER_RUN[1]} calls a run, about {TOKENS_IN:,} tokens in and {TOKENS_OUT} out a call).")
    if args.estimate or not args.planner:
        if not args.planner and not args.estimate:
            print("Pick --planner deepseek or --planner openrouter to run it.")
        return 0
    key = {"deepseek": "DEEPSEEK_API_KEY", "openrouter": "OPENROUTER_API_KEY"}[args.planner]
    if not os.environ.get(key):
        raise SystemExit(f"Set {key} first (it is read from your environment or the demo's .env).")

    saved = {k: os.environ.get(k) for k in ("LLM_MAX_STEPS", "CUA_TOKEN_LOG", "CUA_TOKEN_TAG", "CUA_SCENARIOS")}
    try:
        return _run(args, saved)
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def _run(args: argparse.Namespace, saved: dict) -> int:
    os.environ["LLM_MAX_STEPS"] = str(args.max_steps)
    log = Path(tempfile.mkdtemp()) / "tokens.jsonl"
    os.environ["CUA_TOKEN_LOG"] = str(log)
    extra = ["--planner", args.planner] + (["--model", args.model] if args.model else [])
    lines = ["| Demo | Scenario | Scripted planner | Model |", "|---|---|---|---|"]
    for demo, scenarios in SAMPLE.items():
        os.environ["CUA_SCENARIOS"] = "|".join(scenarios)
        os.environ["CUA_TOKEN_TAG"] = demo
        fe = importlib.import_module(f"{demo}.fault_eval")
        result = fe.evaluate(ROOT / demo / "docs" / "fault_report_sample_model.md", extra)
        scripted = _scripted(demo, scenarios)
        for r in result["rows"]:
            ref = next((v for k, v in scripted.items() if k.lower().startswith(r["scenario"].lower()[:30])), "-")
            lines.append(f"| {demo} | {r['scenario']} | {ref} | {'yes' if r['recovered'] else 'no'}: {r['detail'][:60]} |")
    os.environ.pop("CUA_SCENARIOS", None)
    sent = [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
    tokens = sum(r["tokens"] for r in sent)
    print("\n" + "\n".join(lines))
    print(f"\n{len(sent)} model calls, about {tokens:,} input tokens sent (the planner's estimate; "
          f"about ${tokens * PRICE_IN / 1e6 + len(sent) * TOKENS_OUT * PRICE_OUT / 1e6:.2f} at list price). "
          "Your provider's dashboard shows what was billed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
