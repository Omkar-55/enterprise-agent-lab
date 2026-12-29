#!/usr/bin/env python3
"""LLM feature cost and latency report, with what-if scenarios.

From request logs (one row per model call) and a price table you supply:
per feature - calls, success rate, cost per call and per successful call,
total cost, token percentiles, cache share, latency p50/p95/p99 - plus a
monthly run-rate. Scenarios re-price the same traffic: a cheaper model, more
prompt caching, or an output-token cap. Quality and latency of another model
cannot be predicted from logs; the report says so.

Standard library only.

Usage:
  llm_costs.py requests.csv --prices prices.json [--scenarios scenarios.json]
               [--monthly-scale 1.0] [--format json|md]
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path


_NUM_WITH_COMMAS = re.compile(r"-?\d{1,3}(,\d{2,3})+(\.\d+)?")
_PLAIN_NUM = re.compile(r"\d+(\.\d+)?")


class CleanDictReader(csv.DictReader):
    """csv.DictReader for real exports: headers like ' Invoice Date ' become
    'invoice_date', cells are trimmed, and grouped numbers like 1,20,000.50
    lose their commas; (1,200) becomes -1200."""

    @property
    def fieldnames(self):
        names = csv.DictReader.fieldnames.fget(self)
        if not names:
            return names
        return [re.sub(r"[\s\-]+", "_", (h or "").strip().lower()) for h in names]

    @fieldnames.setter
    def fieldnames(self, value):
        csv.DictReader.fieldnames.fset(self, value)

    def __next__(self):
        row = super().__next__()
        out = {}
        for k, v in row.items():
            if isinstance(v, str):
                v = v.strip()
                neg = v.startswith("(") and v.endswith(")")
                core = v[1:-1].strip() if neg else v
                if _NUM_WITH_COMMAS.fullmatch(core) or (neg and _PLAIN_NUM.fullmatch(core)):
                    v = ("-" if neg else "") + core.replace(",", "")
            out[k] = v
        return out


def pct(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    k = (len(xs) - 1) * p / 100
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def call_cost(r, prices, model=None, cached_share=None, max_out=None):
    m = model or r["model"]
    if m not in prices:
        raise KeyError(f"no price for model {m!r}; add it to the price file")
    p = prices[m]
    inp = r["input_tokens"]
    cached = r["cached_input_tokens"] if cached_share is None else int(inp * cached_share)
    out = r["output_tokens"] if max_out is None else min(r["output_tokens"], max_out)
    return ((inp - cached) * p["input"] + cached * p.get("cached_input", p["input"]) + out * p["output"]) / 1e6


def load(path):
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in CleanDictReader(f):
            rows.append({"ts": datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00")), "feature": r["feature"], "model": r["model"],
                         "input_tokens": int(r["input_tokens"]), "cached_input_tokens": int(r.get("cached_input_tokens") or 0),
                         "output_tokens": int(r["output_tokens"]), "latency_ms": float(r["latency_ms"]),
                         "success": (r.get("success") or "true").lower() in ("true", "1", "yes"), "user_id": r.get("user_id", "")})
    if not rows:
        raise ValueError("no requests in the log")
    return rows


def report(rows, prices, scenarios=(), monthly_scale=1.0):
    span_days = max(1e-9, (max(r["ts"] for r in rows) - min(r["ts"] for r in rows)).total_seconds() / 86400)
    month_factor = 30 / span_days * monthly_scale
    by = defaultdict(list)
    for r in rows:
        by[r["feature"]].append(r)
    feats = {}
    for f, rs in sorted(by.items()):
        costs = [call_cost(r, prices) for r in rs]
        ok = [r for r in rs if r["success"]]
        lat = [r["latency_ms"] for r in rs]
        total = sum(costs)
        feats[f] = {
            "model": sorted({r["model"] for r in rs}), "calls": len(rs), "success_rate": round(len(ok) / len(rs), 4),
            "cost_total": round(total, 4), "cost_per_call": round(total / len(rs), 6),
            "cost_per_successful_call": round(total / len(ok), 6) if ok else None,
            "monthly_cost": round(total * month_factor, 2),
            "input_tokens_p50": pct([r["input_tokens"] for r in rs], 50), "output_tokens_p95": round(pct([r["output_tokens"] for r in rs], 95), 1),
            "cache_share": round(sum(r["cached_input_tokens"] for r in rs) / max(1, sum(r["input_tokens"] for r in rs)), 3),
            "latency_p50_ms": round(pct(lat, 50)), "latency_p95_ms": round(pct(lat, 95)), "latency_p99_ms": round(pct(lat, 99)),
            "users": len({r["user_id"] for r in rs if r["user_id"]}),
        }
    total_month = sum(v["monthly_cost"] for v in feats.values())
    for v in feats.values():
        v["share_of_spend"] = round(v["monthly_cost"] / total_month, 3) if total_month else 0
    users = {r["user_id"] for r in rows if r["user_id"]}
    out_sc = []
    for s in scenarios:
        rs = by.get(s["feature"], [])
        if not rs:
            out_sc.append({**s, "error": "feature not in log"})
            continue
        before = sum(call_cost(r, prices) for r in rs)
        after = sum(call_cost(r, prices, s.get("model"), s.get("cached_share"), s.get("max_output_tokens")) for r in rs)
        caveat = []
        if s.get("model"):
            caveat.append("quality and latency on the new model are unknown; run the feature's eval set before switching")
        if s.get("max_output_tokens"):
            cut = sum(1 for r in rs if r["output_tokens"] > s["max_output_tokens"]) / len(rs)
            caveat.append(f"{cut:.0%} of current answers are longer than the cap and would be cut off")
        if s.get("cached_share") is not None:
            caveat.append("needs a stable prompt prefix (system prompt, documents) placed first in the request")
        out_sc.append({**s, "monthly_before": round(before * month_factor, 2), "monthly_after": round(after * month_factor, 2),
                       "monthly_saving": round((before - after) * month_factor, 2),
                       "saving_pct": round(1 - after / before, 3) if before else None, "caveats": caveat})
    out_sc.sort(key=lambda x: -x.get("monthly_saving", 0))
    return {"log_days": round(span_days, 2), "calls": len(rows), "monthly_cost_total": round(total_month, 2),
            # per-user cost only when the log is the full traffic: a sample does not tell us the real user count
            "monthly_cost_per_active_user": round(total_month / len(users), 4) if users and monthly_scale == 1.0 else None,
            "features": feats, "scenarios": out_sc}


def to_markdown(res, cur):
    L = [f"# LLM cost and latency ({res['calls']} calls over {res['log_days']} days)", "",
         f"**Monthly run-rate:** {cur} {res['monthly_cost_total']:,.2f}"
         + (f", {cur} {res['monthly_cost_per_active_user']:,.3f} per active user" if res["monthly_cost_per_active_user"] else ""), "",
         "| Feature | Model | Calls | Success | Cost/successful call | Monthly | Share | Cache | p50 / p95 / p99 latency (ms) |",
         "|---|---|---|---|---|---|---|---|---|"]
    for f, v in sorted(res["features"].items(), key=lambda kv: -kv[1]["monthly_cost"]):
        L.append(f"| {f} | {', '.join(v['model'])} | {v['calls']} | {v['success_rate']:.1%} | {v['cost_per_successful_call']:.5f} | "
                 f"{v['monthly_cost']:,.2f} | {v['share_of_spend']:.0%} | {v['cache_share']:.0%} | {v['latency_p50_ms']} / {v['latency_p95_ms']} / {v['latency_p99_ms']} |")
    if res["scenarios"]:
        L += ["", "## What-if scenarios (same traffic, re-priced)", "", "| Scenario | Monthly before | After | Saving | Caveats |", "|---|---|---|---|---|"]
        for s in res["scenarios"]:
            if "error" in s:
                L.append(f"| {s['name']} | - | - | - | {s['error']} |")
            else:
                L.append(f"| {s['name']} | {s['monthly_before']:,.2f} | {s['monthly_after']:,.2f} | {s['monthly_saving']:,.2f} ({s['saving_pct']:.0%}) | {'; '.join(s['caveats'])} |")
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("requests", type=Path)
    p.add_argument("--prices", type=Path, required=True)
    p.add_argument("--scenarios", type=Path)
    p.add_argument("--monthly-scale", type=float, default=1.0, help="multiply traffic, e.g. 3 for a planned rollout to 3x users")
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    try:
        prices = json.loads(a.prices.read_text())
        res = report(load(a.requests), prices["per_million_tokens"], json.loads(a.scenarios.read_text()) if a.scenarios else [], a.monthly_scale)
    except (FileNotFoundError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    res["currency"] = prices.get("currency", "")
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res, res["currency"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
