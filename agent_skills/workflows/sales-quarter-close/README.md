# Sales quarter close: forecast call and commission accrual

**The job:** in the last week of the quarter, sales ops runs the forecast call
and finance books the commission accrual. They usually work from two
spreadsheets that disagree. This workflow runs both from one CRM export:

| Step | Skill |
|---|---|
| Deal hygiene flags and the call per rep | [pipeline-review](../../skills/pipeline-review) |
| Payout per rep if only booked deals count, if commit closes, if best case also closes (with the plan's accelerators) | [sales-commission-calc](../../skills/sales-commission-calc) |
| The commission riding on commit deals with high-severity hygiene flags | (this workflow) |

```bash
python3 run_quarter_close.py --as-of 2026-12-29 --quarter-start 2026-10-01 --quarter-end 2026-12-31 --format md
```

## What comes out (synthetic CRM export in `data/`)

```text
Team call 12,800,000 (risk-adjusted 10,100,000) against quota 16,500,000.
Commission accrual: 552,000 booked, 1,054,000 if commit closes, 1,960,000 if best case also closes.
228,000 of the expected accrual rides on commit deals with high-severity hygiene flags.

| Rep    | Payout now | If commit closes | If best case closes | Rides on flagged commit | Flagged commit deals |
| Ananya | 176,000    | 458,000          | 458,000             | 120,000                 | D-303 (STALE, EARLY_COMMIT) |
| Farhan | 128,000    | 236,000          | 292,000             | 108,000                 | D-306 (CLOSE_DATE_PASSED, STALE, PUSHED) |
| Leela  | 248,000    | 360,000          | 1,210,000           | 0                       | - |
```

Finance can accrue the expected INR 10.5 lakh and question INR 2.3 lakh of it.
That is the share riding on two commit deals the pipeline review flags: one in
commit at proposal stage with no activity for 24 days, and one whose close
date has already passed. Leela's best case would more than triple her payout,
because one large deal would take her into the accelerator tiers. That makes
her best case the number to watch.

## Data

- `crm_deals.csv`: one CRM export, the pipeline review's deals plus deal type
  and term for the commission plan.
- `quotas.csv`, `reps.csv`, `comp_plan.json`: quotas, reps and an illustrative
  plan.

## Limits

- Open deals are priced as if they close on the last day of the quarter.
- Splits, clawbacks and draws come from the CRM export only if it carries them.
  This example has none.
- All data is synthetic.
