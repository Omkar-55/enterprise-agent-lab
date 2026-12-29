---
name: cloud-cost-review
description: Runs a weekly cloud cost (FinOps) review from billing exports - finds spend anomalies per project and service against each series' own baseline and groups them into events with extra spend so far, lists waste (idle VMs, unattached disks, old snapshots, unused load balancers) with monthly savings, measures untagged spend, and projects month-end spend per team against budget. Use when a user shares AWS, Azure or GCP cost and usage data or a billing CSV and asks why costs went up, what to cut, whether a team will exceed budget, or for a FinOps or cloud spend report. For per-feature LLM token costs and latency use llm-cost-latency.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: finops
---

# Cloud cost review

The weekly FinOps question is always the same: what changed, who owns it, and
what can we turn off. The script answers the first part with numbers; you
connect them (an anomaly and an idle resource are often the same thing) and
write the actions.

## Inputs

- `daily_costs.csv`: date, project, service, team (blank if untagged), cost.
  Aggregate the provider's billing export to this grain first.
- `resources.csv` (optional): resource_id, project, type (vm, disk, snapshot,
  load_balancer), avg_cpu_pct_14d, attached, age_days, monthly_cost,
  requests_14d.
- `budgets.csv` (optional): team, monthly_budget.
- Dates can be ISO or day first (`01/12/2026`, `01-Dec-2026`). Costs must be
  in one currency; with a `currency` column holding several values the script
  stops rather than mix them.

## Steps

1. Run:
   ```bash
   python3 scripts/cost_review.py daily_costs.csv --as-of 2026-12-28 \
     --resources resources.csv --budgets budgets.csv --format md
   ```
2. Read [references/finops_playbook.md](references/finops_playbook.md).
3. Write the review:
   - **Act today:** ongoing anomalies, largest daily extra first, each with
     its likely cause and the owner team; link any idle resource in the same
     project;
   - teams projected over budget and by how much;
   - waste list with total monthly savings;
   - untagged spend and which projects need tags.

## Rules

- Do not stop or delete resources; list them for their owners.
- An anomaly is a change, not necessarily a mistake (a launch can raise cost
  on purpose). Ask before calling it waste.
- Keep the provider's currency.

## Example

`examples/` is four weeks of synthetic spend (USD). As of 28 Dec 2026:

- **Anomalies:** AI inference in search-prod tripled from 22 Dec (181 to 602 a
  day, ongoing, about 3,100 extra so far). A sandbox GPU left running has cost
  about 1,260 extra since 20 Dec and is still running. A one-day warehouse
  backfill added 584.
- **Waste:** 5,984 a month of idle resources, most of it the same sandbox GPU.
- **Budget:** discovery is projected 8.7% over its budget.
- **Tagging:** 8.3% of spend has no team tag.
