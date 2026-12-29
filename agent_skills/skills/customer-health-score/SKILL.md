---
name: customer-health-score
description: Scores B2B customer health from account data - seat usage and its trend, feature adoption, support load and P1s, NPS, relationship signals (champion left, no exec contact) and overdue invoices - into an explainable 0-100 score with green, amber or red, names the biggest drags per account, ranks renewals at risk by ARR (including green accounts whose champion left) and lists expansion candidates, with a save play per risk. Use when a user shares account, usage, support or CRM data and asks about churn risk, customer health, renewals at risk, which accounts to prioritise, QBR prep or where to expand.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: customer-success
---

# Customer health score

Churn usually shows up months early in usage, support and people changes.
This skill turns those signals into a score a CSM can explain line by line,
and a renewal risk list ordered by what is at stake.

## Inputs

`accounts.csv` with: account_id, name, arr, renewal_date, seats_purchased,
seats_active_30d, seats_active_prev_30d, core_feature_adoption_pct,
tickets_90d, p1_tickets_90d, nps (0-10, optional), champion_left (yes/no),
days_since_exec_meeting, invoice_days_overdue. Blank fields are allowed and
reported as missing data.
- Dates can be ISO or day first (`15/02/2027`, `15-Feb-2027`). ARR must be in
  one currency; with a `currency` column holding several values the script
  stops rather than mix them.

## Steps

1. Run:
   ```bash
   python3 scripts/health.py accounts.csv --as-of 2026-12-29 --format md
   ```
   Weights and tier cut-offs are in `assets/health_model.json`.
2. Read [references/scoring_and_plays.md](references/scoring_and_plays.md).
3. Write the brief:
   - ARR at risk in the renewal window and the accounts behind it, highest
     stakes first, each with its main drag and a save play with an owner;
   - green accounts with a warning sign (champion left, sharp usage drop);
   - expansion candidates;
   - missing data to collect.

## Rules

- The score is a rule of thumb, not a prediction. Say so, and suggest fitting
  weights to past churn once there is enough history.
- Never share the score or internal notes with the customer.
- Do not contact customers; draft outreach only if asked.

## Example

`examples/accounts.csv` holds seven synthetic accounts. As of 29 Dec 2026,
INR 1.11 crore of ARR renewing in the next 120 days is at risk:

- **Harbor Pharma** (red, renews in 48 days): active seats fell 37%, the
  champion left, and it had two P1 tickets.
- **Bluewater Ports** (amber, 33 days): 31 tickets including 3 P1s, an
  NPS answer of 6, and an invoice 20 days overdue.
- **Saffron Hotels** (amber): only 38% of seats are active.
- **Granite Cement** scores green but is on the list because its champion
  left.
- **Kite Insurance** is the expansion candidate.
