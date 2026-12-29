# Held-out messy inputs: cloud-cost-review

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill cloud-cost-review --write`.

## Round 1: 2 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 2 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| cost_dollar_mark | Daily costs written with a currency mark ($390.29) | pass |
| budget_team_case | Budget teams written Payments, Discovery | fail: `budgets eq [{"team": "data", "mtd": 12701.92, "projected_month_end": 14292.44, "budget": 14500.0, "projected_vs_budget": -0.014, "status": "at_risk"}, {"team": "discovery", "mtd": 16282.89, "projected_month_end": 19019.06, "budget": 17500.0, "projected_vs_budget": 0.087, "status": "over"}, {"team": "payments", "mtd": 18363.16, "projected_month_end": 20316.55, "budget": 21500.0, "projected_vs_budget": -0.055, "status": "ok"}, {"team": "unallocated", "mtd": 4307.76, "projected_month_end": 5052.83, "budget": 3500.0, "projected_vs_budget": 0.444, "status": "over"}]` got `[{"team": "Data", "mtd": 0.0, "projected_month_end": 0.0, "budget": 14500.0, "projected_vs_budget": -1.0, "status": "ok"}, {"team": "Discovery", "mtd": 0.0, "projected_month_end": 0.0, "budget": 17500` |
| cost_dates_day_first | Billing export dates day first | pass |

## Round 2: 1 of 2 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 1 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| resource_words_percent | Attached written No, CPU written 2.1% | fail: `monthly_waste_total eq 5984.0` got `null` |
| budget_grouped | Monthly budgets written 21,500 | pass |
