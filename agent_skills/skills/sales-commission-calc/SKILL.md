---
name: sales-commission-calc
description: Calculates sales commissions for a plan period from closed deals and the comp plan - credit by split, quota proration for mid-period joiners, marginal accelerator tiers on new business, renewal rate, multi-year kicker, cap, clawbacks for deals cancelled within the window, draw recovery - and produces a statement per rep with every deal line plus the exceptions to fix before payroll (splits not adding up to 100%, unknown reps, duplicate lines, deals outside the period). Use when a user shares closed-won deals or bookings with a commission or incentive plan and asks to calculate commissions, check a payout, explain a rep's statement, model accelerators or prepare incentive payroll. For forecasting the open pipeline, use pipeline-review.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: sales-operations
---

# Sales commission calculator

Commission errors cost trust with the sales team faster than almost anything.
This skill does the arithmetic the same way every time and leaves an
explainable statement for each rep.

## Inputs

- `deals.csv`: deal_id, rep, close_date, type (new, expansion or renewal),
  acv, term_months, split_pct, cancelled_date. Use one line per rep per deal.
- `reps.csv`: rep, role, quarterly_quota, start_date, draw_paid.
- A plan file shaped like `assets/comp_plan.json`, with rates, tiers, cap,
  multi-year kicker and clawback window. Build it from the user's plan
  document and show them the rates you used.
- Dates can be ISO or day first (`07/10/2026`, `07-Oct-2026`). Deal values must
  be in one currency; with a `currency` column holding several values the
  script stops rather than mix them.

## Steps

1. Run:
   ```bash
   python3 scripts/commissions.py deals.csv --reps reps.csv --plan plan.json --format md
   ```
2. Read [references/statement_review.md](references/statement_review.md).
3. Deliver:
   - the exceptions to fix before payroll, first;
   - a payout table per rep;
   - for any rep who asks, their statement in words: bands, deals,
     adjustments.

## Rules

- This prepares numbers for review. Payroll and sales operations approve and
  pay them.
- Never adjust splits, dates or amounts to resolve an exception. List it.
- Say plainly that clawbacks use the base rate unless earlier statements show
  the rate actually paid.

## Example

`examples/` has 16 synthetic deal lines and 4 reps for Q4 2026. Total payout
is INR 11.45 lakh.

- **Anika:** 122% attainment, so INR 13 lakh of credit is paid at the 1.5x
  accelerator.
- **Dev:** INR 1.12 lakh is clawed back for an August deal cancelled in
  November.
- **Chitra:** joined on 16 Nov, so her quota is halved, and INR 1.5 lakh of
  draw is recovered.
- **Before payroll:**
  - D-4110's splits add up to only 80%;
  - D-4112 is credited to someone not on the rep list;
  - a January deal is excluded from this period.
