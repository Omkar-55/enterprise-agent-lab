# AI feature review checklist

Use this when drafting or reviewing the AI-specific parts of a PRD. Each line is
something a reviewer will ask; answer it in the PRD, not in the meeting.

## Problem fit
- Would a rule, a search box or a form solve it? Say why AI is needed.
- What does a wrong answer cost the user, in money or time?

## Evaluation
- Golden set: at least 100 real (or realistic) cases for a first launch, with
  hard and adversarial cases, labelled by someone who does the job today.
- Pass bar set before the first run, not after. Report it per segment
  (language, customer tier, case type), not only on average.
- Separate metrics for correctness, refusals that should not happen, and
  harmful answers. A harmful-answer rate has its own, stricter bar.
- Re-run the set on every prompt or model change; sample production weekly.

## Guardrails
- What the product does when confidence is low: ask, hand to a human, or show
  sources.
- Personal and payment data: what the model sees, what is logged, retention.
- Actions with side effects (refunds, emails, payouts) need a human approval
  step or hard limits.
- A kill switch that turns the AI path off without a deploy.

## Cost and latency
- Cost per task at target volume, and the ceiling that triggers a review.
- p95 latency budget for the user's flow.

## Launch
- Staged rollout with exit criteria per stage.
- Support has a script for "the AI got it wrong".
- Sales knows what not to promise.
