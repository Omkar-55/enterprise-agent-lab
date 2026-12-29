# Account review: customer health plus receivables

**The job:** a weekly review where customer success and finance agree one
plan per account. Without it, a dunning email can land in the middle of a
renewal save, or an expansion can be pitched to a customer who is 40 days late
on payment.

This workflow chains [collections-prioritiser](../../skills/collections-prioritiser)
and [customer-health-score](../../skills/customer-health-score). The
receivables age feeds the billing part of the health score, and each account
gets one owner and one next step.

```bash
python3 run_account_review.py --as-of 2026-12-29 --format md
```

## What comes out (synthetic data in `data/`)

| Account | Health | Overdue | Plan |
|---|---|---|---|
| Larkspur Logistics (52 lakh ARR, renews in 53 days) | red | 13 lakh at 59 days, plus 4.2 lakh disputed | Joint save. Pause reminders; one call with finance covering the save plan, a payment date and the dispute |
| Granite Health (28 lakh, 43 days) | amber | 7 lakh at 75 days, broken promise | Joint save |
| Orchid Learning | green, seats nearly full | 5.75 lakh at 40 days | Collect first, then the expansion conversation |
| Copperline Retail | green | 8.5 lakh at 9 days | Normal reminder |
| Tidewater Insurance | green, seats nearly full | none | Expansion conversation |
| Fernhill Foods | green | none | Nothing this week |

In total, INR 80 lakh of ARR needs a joint save, and 24.2 lakh of the 34.25
lakh overdue sits on accounts at risk.

## How the pieces fit

1. `ar_worklist.py` ages the invoices and flags broken promises and disputes.
2. The oldest days overdue is written into the account data, so the health
   score's billing part comes from receivables, not a CRM field.
3. `health.py` scores the accounts and lists renewal risk and expansion
   candidates.
4. `run_account_review.py` picks one plan per account: joint save, save play,
   collect first, expand, collect or monitor.

## Limits

- The plan rules are simple and visible in the script; tune them to the team.
- Account and customer ids must match across the CRM and billing exports.
- All data is synthetic.
