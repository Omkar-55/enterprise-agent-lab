---
name: ab-test-readout
description: Reads out an A/B or multivariate product experiment the way a careful data scientist would - checks sample ratio mismatch first, then computes lift, confidence intervals and p-values for conversion and mean metrics (Holm-corrected across treatments), checks guardrail metrics against harm limits, reports the minimum detectable effect, and gives a ship / don't ship / keep running / invalid decision with reasons; also plans sample sizes before a test. Use when a user shares experiment results or counts per variant, asks whether a test won, whether to ship a feature, why results look odd, or how many users or how long a test needs.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: product-analytics
---

# A/B test readout

Product teams ship on experiment readouts, so a wrong readout ships the wrong
thing. The script does the statistics; you check the setup, explain the
result and say what to do next.

## Steps

1. **Put the results in the experiment JSON** (see `examples/ai_product_qa.json`):
   expected split, primary metric, guardrails with a direction and harm limit,
   and per variant the users plus each metric as a proportion (`successes`,
   optional `n`) or a mean (`mean`, `sd`, `n`). Ask the user for the primary
   metric and guardrails if they are not stated; do not pick the primary after
   seeing the results.
2. **Run:**
   ```bash
   python3 scripts/readout.py readout experiment.json --format md
   ```
3. **Read** [references/reading_experiments.md](references/reading_experiments.md)
   and write the readout:
   - the decision in one line, with the primary lift and its interval;
   - SRM status (if mismatched, stop there and say what to investigate);
   - guardrails, including any "not yet ruled out";
   - what to do next (ship, extend the test with the users needed, or a
     follow-up test).
4. **Planning a test:** `readout.py plan --baseline 0.042 --relative-mde 0.05`
   gives users per arm; divide by daily traffic for the duration, and round up
   to whole weeks.

## Rules

- Never report a result from a test with SRM as a win or a loss.
- Do not hunt through segments for a significant one and present it as the
  finding; label any segment cut as a hypothesis.
- The normal approximation needs reasonable sample sizes (hundreds of
  conversions); say so if counts are tiny.

## Example

| File | Decision | Why |
|---|---|---|
| `ai_product_qa.json` | ship with caution | Orders +9.4% (CI +3.3% to +15.4%); page load +1.5% is within its 5% limit, but returns could still be up to 17.8% worse |
| `srm_broken.json` | invalid | Looks like +9.6%, but the split is 52.4/47.6 (p = 1e-14) |
| `search_ranking_three_arm.json` | keep running | +6.6% and -3.2%, neither significant; it can only detect about 20% and needs about 1,22,000 users per arm (it has 6,000) to detect 5% |
