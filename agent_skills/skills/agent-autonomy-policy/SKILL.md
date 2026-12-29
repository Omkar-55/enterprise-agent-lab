---
name: agent-autonomy-policy
description: Decides which steps an AI agent may take on its own and which need a person, from the cost of a mistake (who it reaches, the money it moves, the data it touches) and whether it can be undone, then checks each against the agent's tested error rate - a level per action (auto, auto with logging, approve each, never alone), the reasons, the expected monthly cost of its errors if left unchecked, and what evidence would let it step down. Use when a product team is deciding how much autonomy to give an AI agent or copilot, writing a human-in-the-loop policy, reviewing an agent's tool list before launch, or asked "can the agent do this without approval?". For testing the agent's answers themselves, use eval-case-writer; for a launch decision on an AI feature, use prd-launch-brief.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: ai-product
---

# Agent autonomy policy

Every agent launch comes down to one table: which tool calls the agent may make
alone. Teams usually argue it from intuition. This skill sets it from the cost
of a mistake and the evidence that the agent rarely makes one, so the argument
is about the limits, not each action.

## Inputs

- A CSV with one row per agent action: `action, undo, reaches, max_money_inr,
  data, per_day, eval_cases, error_rate_pct`. Headers and values may be written
  loosely (Yes, "within 24 hours", ₹2,500, 0.5%).
- `assets/autonomy_policy.json`: the money limits, the evidence needed, and
  the names the script accepts for reach and data. Edit it to your risk appetite.

## Steps

1. Build the action list from the agent's tools. Ask the team for anything you
   can't see (how far a step reaches, what it costs when wrong).
2. Run:
   ```bash
   python3 scripts/autonomy.py actions.csv --format md
   ```
3. Read [references/levels.md](references/levels.md) for how each level is set.
4. Deliver:
   - the table of actions and levels, strictest first, with the reason for each;
   - for each action held at approve only for lack of evidence, the test that
     would let it step down;
   - the expected monthly cost of errors for steps that move money;
   - any warnings: values the script read as the riskier option.

## Exit codes

0 when no action is never-alone, 1 when at least one is (so a pipeline can stop on it), 2 when the input can't be read.

## Rules

- The blast radius sets the level; the evidence can only make it stricter. Never
  lift a level because a team is confident.
- An unknown reach, data class or undo answer is read as the riskier one, and
  said. Don't change the input to get a softer answer.
- Never alone means the agent may prepare the step, never take it.
- The error cost is a planning figure from the tested error rate, not a forecast.
