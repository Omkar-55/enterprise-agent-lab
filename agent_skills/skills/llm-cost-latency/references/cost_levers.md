# LLM cost and latency levers

Cost per call = (uncached input x input price + cached input x cached price +
output x output price) / 1,000,000. Measure it per successful call: a cheap
call that fails and is retried is not cheap.

| Lever | Typical effect | Risk | Check before shipping |
|---|---|---|---|
| Smaller model for simple tasks (classification, extraction, routing) | Large cost cut, faster | Accuracy drop on hard cases | Run the feature's eval set on the smaller model |
| Prompt caching (stable prefix first) | Cuts input cost on long prompts | Needs prompt restructuring | Cache hit share after the change |
| Output cap / shorter answer instructions | Cuts output cost and latency | Truncated answers | Share of answers above the cap today |
| Fewer retrieved chunks | Cuts input tokens | Missing context | Retrieval eval (recall of the right passage) |
| Batch or async for non-interactive work | Lower price tiers where offered | Slower | Whether the user waits for the result |
| Routing (small model first, large on low confidence) | Mix of both | Complexity | Share escalated and its quality |

## Latency

Report p50, p95 and p99, not the average. Interactive features feel slow above
a couple of seconds at p95; streaming the first tokens helps perceived speed.
Output length drives latency more than input length.

## Unit economics

Monthly cost per active user = monthly run-rate / active users. Compare it with
revenue per user for the feature's plan to see whether it pays for itself.
