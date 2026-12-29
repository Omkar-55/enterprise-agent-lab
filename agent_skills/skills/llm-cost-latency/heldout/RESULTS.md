# Held-out messy inputs: llm-cost-latency

**3 of 6 passed.** Six request-log exports with the slips real logging pipelines produce, priced with the placeholder price table.

The expected results were written before the script was run on these files, and the script was not
changed afterwards to pass them. Regenerate with `python3 harness/heldout_eval.py --skill llm-cost-latency --write`.

| Case | What is messy about it | Result |
|---|---|---|
| tokens_grouped | Token counts exported with thousands separators (10,000) | pass |
| success_variants | success written as TRUE, Y, 0 and error by different services | fail: `features.faq_bot.success_rate eq 0.5` got `0.25` |
| unknown_model | A model that is not in the price table | pass |
| latency_seconds | Latency logged in seconds under latency_s | pass |
| repeated_header | Two log files concatenated, so the header row appears again mid-file | fail: `features.faq_bot.calls eq 2` got `null` |
| cached_exceeds_input | A broken row reports more cached tokens than input tokens | fail: `features.faq_bot.cost_total gte 0.0042` got `0.0026` |

## What the failures mean

Three real gaps. A success value of Y is counted as a failure, because only true, 1 and yes are read as success, so the success rate halves and cost per successful call doubles. Two concatenated logs with a repeated header row stop the run with an unclear error (it names the bad timestamp, not the repeated header). And a broken row with more cached tokens than input tokens is priced below its own uncached twin instead of being flagged, which understates cost. The first two fail loudly or visibly; the third is the one that matters, because it is silent. No script was changed for these files.
