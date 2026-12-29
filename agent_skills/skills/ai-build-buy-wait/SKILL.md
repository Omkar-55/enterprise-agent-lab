---
name: ai-build-buy-wait
description: Decides whether to build an AI feature in-house, buy a vendor tool, or wait for prices to fall - the net value of each option over a horizon from volume, value per task, setup, monthly and per-task costs, the month each pays back, which hard requirements each meets or misses (quality bar, data kept in India, launch deadline), the volume at which building overtakes buying, and whether the answer is a close call. Use when a product or platform team is choosing between building with an LLM, a vendor's AI product or waiting, writing the build vs buy section of a business case, or asked "should we build this ourselves?". For the launch brief itself use prd-launch-brief; for the running cost of an LLM feature already live, use llm-cost-latency.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: ai-product
---

# Build, buy or wait for an AI feature

Build versus buy for AI is usually argued in slides with one number each. This
skill puts the options on the same footing: the same volume, the same value per
task, costs from launch, and the requirements as gates rather than as points.
Waiting is an option too, because model and vendor prices fall.

## Inputs

- A JSON file with the feature's volume and value per task, the requirements,
  and each option's costs, quality and time to launch. See
  [references/method.md](references/method.md) for every field. Figures may be
  written loosely (₹6,00,000, 92%, Yes, "3 months").

## Steps

1. Get the figures from the team: tasks a month, what one task is worth (time
   saved or revenue), vendor quotes, the build estimate, and the quality each
   reached on the same test set.
2. Run:
   ```bash
   python3 scripts/build_buy_wait.py feature.json --format md
   ```
3. Deliver:
   - the recommendation and its reasons in two lines, with any close call or
     caution;
   - the table of options: net value, monthly net, launch month, payback,
     requirements met;
   - the volume at which building overtakes buying, against today's volume;
   - the assumptions the answer is most sensitive to (value per task, the wait
     price drop), and what to check before deciding.

## Exit codes

0 when it gives a recommendation (including none), 2 when the input can't be read or a figure is blank.

## Rules

- A blank figure is not zero. Ask for it.
- Requirements are gates: an option that misses one is not recommended however
  much it is worth.
- Quality figures only compare if both were measured on the same test set. Say
  so if they were not.
- A close call goes to the team as a close call, with the assumption that would
  flip it.
