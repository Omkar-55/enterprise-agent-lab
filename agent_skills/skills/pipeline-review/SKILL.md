---
name: pipeline-review
description: Prepares the weekly sales forecast call from a CRM export - flags deal hygiene problems (close dates in the past, deals committed too early, no recent activity, no next step, stuck in stage, close date pushed repeatedly, zero amounts, deals big enough to swing the quarter), and rolls up closed won, commit, best case, weighted pipeline, gap to quota, coverage and a risk-adjusted call per rep and for the team, with the questions to ask each rep. Use when a user shares opportunities or deals from Salesforce, HubSpot or another CRM and asks for a pipeline review, forecast, deal inspection, commit vs quota, coverage, or which deals are at risk this quarter. For calculating what reps earn on deals already closed, use sales-commission-calc.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: revenue-operations
---

# Pipeline review

A forecast call goes well when everyone looks at the same flagged deals and
the gap between the rep's call and a risk-adjusted call. This skill builds
both from a CRM export.

## Inputs

- `deals.csv`: deal_id, account, owner, stage, amount, close_date,
  forecast_category (commit, best_case, pipeline, closed, omitted); optional
  stage_entered_date, last_activity_date, next_step, close_date_changes.
- `quotas.csv`: owner, quota for the quarter.
- Stage names, probabilities and benchmarks are in `assets/stages.json`; map
  the CRM's stage names to these first and say how you mapped them.
- Dates can be ISO or day first (`14/11/2026`, `14-Nov-2026`). Deal amounts
  must be in one currency; with a `currency` column holding several values the
  script stops rather than mix them.

## Steps

1. Run:
   ```bash
   python3 scripts/pipeline.py deals.csv --quotas quotas.csv --as-of 2026-12-29 \
     --quarter-start 2026-10-01 --quarter-end 2026-12-31 --format md
   ```
2. Read [references/forecast_hygiene.md](references/forecast_hygiene.md).
3. Write the prep note:
   - the team call vs quota and the risk-adjusted call, in one line;
   - per rep: call, risk-adjusted call, and the one deal that decides their
     quarter;
   - deals to inspect, highest risk first, each with the question to ask;
   - data fixes for RevOps (missing next steps, zero amounts).

## Rules

- Flags are prompts for a conversation, not verdicts on a rep. Word them as
  questions.
- Do not change CRM records; list the fixes for the owner to make.
- Amounts stay in the CRM's currency and units.

## Example

`examples/` is a synthetic quarter for three reps (INR). As of 29 Dec 2026:

- **Team:** the call is 1.28 crore against a 1.65 crore quota (78%). It drops
  to 61% once two flagged commit deals come out.
- **Ananya:** her 15 lakh "commit" (Bluewater Ports) is still at proposal, has
  had no activity for 24 days and has slipped twice.
- **Farhan:** his 12 lakh commit (Delta Telecom) passed its close date on
  20 Dec after slipping three times.
- **Leela:** her quarter hangs on a 65 lakh best-case deal that has been stuck
  in proposal for 28 days.
