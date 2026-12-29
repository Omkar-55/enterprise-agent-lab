---
name: llm-cost-latency
description: Analyses the cost and latency of LLM features from request logs and a price table - per feature calls, success rate, cost per successful call, monthly run-rate and share of spend, cache share, token and latency percentiles (p50, p95, p99), cost per active user - and prices what-if scenarios on the same traffic (a smaller model, more prompt caching, an output-token cap, more users) with the caveats each one carries. Use when a user shares LLM or AI API usage logs, token counts or a bill and asks what their AI features cost, why the bill went up, how to cut cost or latency, which model to use, or what a rollout will cost. For the wider cloud bill (compute, storage, tagging) use cloud-cost-review. For deciding whether to build or buy an AI feature in the first place, use ai-build-buy-wait.
license: MIT
compatibility: Needs Python 3.9+ (standard library only). The bundled price file is a placeholder; supply real prices.
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: ai-platform
---

# LLM cost and latency

AI features have unit economics like any other product. This skill turns call
logs into cost and latency per feature and prices the usual savings levers
before anyone changes a prompt or a model.

## Inputs

- `requests.csv`, one row per model call: timestamp, feature, model,
  input_tokens, cached_input_tokens, output_tokens, latency_ms, success,
  user_id (optional).
- A price file like `assets/prices.example.json`. **The bundled prices are
  placeholders.** Ask the user for their provider's current price list (per
  million input, cached input and output tokens) and never present placeholder
  results as real costs.
- Optional `scenarios.json`: each with feature plus `model`, `cached_share` or
  `max_output_tokens`.

## Steps

1. Run:
   ```bash
   python3 scripts/llm_costs.py requests.csv --prices prices.json \
     --scenarios scenarios.json --monthly-scale 1 --format md
   ```
   `--monthly-scale` multiplies traffic: use 100 if the log is a 1% sample, 3
   for a planned rollout to 3x users. Cost per active user is only reported
   when the log covers all traffic (scale 1).
2. Read [references/cost_levers.md](references/cost_levers.md).
3. Report:
   - monthly run-rate and cost per active user;
   - the feature that dominates spend, and the one with the worst latency
     tail;
   - scenarios ranked by saving, each with its caveat and the check to run
     first (usually the feature's eval set);
   - a recommendation in one line.

## Rules

- Scenario savings assume the same traffic and token counts. A model switch
  is never recommended on cost alone; quality must be checked with evals.
- Do not quote any provider's prices from memory; use the user's price file.
- Logs can contain user ids; report aggregates only.

## Example

`examples/llm_requests.csv` is a synthetic 1% sample of a week of calls from
four features. Run with the placeholder prices and `--monthly-scale 100`:

- **Run-rate:** USD 2,987 a month. Support reply drafts on the large model are
  53% of it.
- **Cheapest change to test:** moving the ticket classifier to the small model
  would cut its cost by 95%, if its eval set holds up.
- **Biggest saving:** support drafts on the medium model save 73%.
- **Latency:** document Q&A has the slowest tail, 18 seconds at p99.
