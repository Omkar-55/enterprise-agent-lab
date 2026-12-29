# Held-out messy inputs: expense-claim-audit

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill expense-claim-audit --write`.

## Round 1: 3 of 5 pass

Five expense claim exports with the slips real claims have, written and pushed before any fix.

First run, before any fix: 3 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| rupee_amount | Amount written ₹2,400 for a G2 meal claim | pass |
| receipt_N | Receipt marked N for a 1,200 taxi ride | pass |
| duplicate_case | The same hotel night claimed twice, merchant once in capitals | pass |
| grade_lower | Grade written g2, meal of 2,600 against the 2,500 limit | fail: `claims[0].findings contains "OVER_DAILY_LIMIT"` got `[]` |
| unknown_category | Category Food, which is not in the policy | fail: `claims[0].decision ne "approve"` got `"approve"` |

## Round 2: 2 of 4 pass

Round 2: four new claim exports, written and pushed with round 1, before any fix.

First run, before any fix: 2 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| receipt_false | Receipt marked FALSE for a 900 claim | pass |
| duplicate_spacing | The same hotel night, merchant written Lake View Residency and Lakeview Residency | fail: `claims[claim_id=Y-3].findings contains "DUPLICATE"` got `[{"severity": "query", "code": "OVER_DAILY_LIMIT", "detail": "hotel on 2026-12-09 totals 14,000 vs daily limit 9,000"}]` |
| grade_space | Grade written G 3, hotel of 13,000 under the 14,000 limit | pass |
| category_taxi | Category Taxi, not a policy category | fail: `claims[0].decision ne "approve"` got `"approve"` |
