# Held-out messy inputs: expense-claim-audit

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill expense-claim-audit --write`.

## Round 1: 5 of 5 pass

Five expense claim exports with the slips real claims have, written and pushed before any fix.

First run, before any fix: 3 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| rupee_amount | Amount written ₹2,400 for a G2 meal claim | pass |
| receipt_N | Receipt marked N for a 1,200 taxi ride | pass |
| duplicate_case | The same hotel night claimed twice, merchant once in capitals | pass |
| grade_lower | Grade written g2, meal of 2,600 against the 2,500 limit | pass |
| unknown_category | Category Food, which is not in the policy | pass |

Round 1 was used for fixes (grades and categories normalised; a category not in the policy is queried, not approved), so it now counts as seen.

## Round 2: 4 of 4 pass

Round 2: four new claim exports, written and pushed with round 1, before any fix.

First run, before any fix: 2 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| receipt_false | Receipt marked FALSE for a 900 claim | pass |
| duplicate_spacing | The same hotel night, merchant written Lake View Residency and Lakeview Residency | pass |
| grade_space | Grade written G 3, hotel of 13,000 under the 14,000 limit | pass |
| category_taxi | Category Taxi, not a policy category | pass |

One miss on new files after the fixes: the same hotel night claimed twice is not caught when the merchant is written Lake View in one and Lakeview in the other.

Round 2 has since been used to make fixes, so it now counts as seen. Round 3 is the honest number.

## Round 3: 0 of 2 pass

Round 3: two new claim exports, written and pushed before the round 2 fixes.

First run, before any fix: 0 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| duplicate_the_and_dot | The same hotel night, merchant The Harbour Inn and Harbour Inn. | fail: `claims[claim_id=Z-2].findings contains "DUPLICATE"` got `[{"severity": "query", "code": "OVER_DAILY_LIMIT", "detail": "hotel on 2026-12-09 totals 13,000 vs daily limit 9,000"}]` |
| grade_hyphen | Grade written G-2, meal of 2,700 against the 2,500 limit | fail: `claims[0].findings contains "OVER_DAILY_LIMIT"` got `[]` |

0 of 2 after the fix from round 2. The fix compared merchants by letters and digits, which catches Lake View against Lakeview but not The Harbour Inn against Harbour Inn; and grade G-2 is still not read as G2. Both are money misses: a duplicate hotel night is approved, and a meal over the limit is approved. They need a fix and a round 4.

## Round 4: 1 of 5 pass

Round 4: five new claim exports, written and pushed before the round 3 fixes.

First run, before any fix: 1 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| dup_leading_the | The same hotel night, merchant The Orchid Residency and Orchid Residency | fail: `claims[claim_id=A-2].findings contains "DUPLICATE"` got `[{"severity": "query", "code": "OVER_DAILY_LIMIT", "detail": "hotel on 2026-12-09 totals 14,400 vs daily limit 9,000"}]` |
| dup_company_suffix | The same hotel night, merchant Orchid Residency Pvt. Ltd. and Orchid Residency | fail: `claims[claim_id=A-4].findings contains "DUPLICATE"` got `[{"severity": "query", "code": "OVER_DAILY_LIMIT", "detail": "hotel on 2026-12-09 totals 14,400 vs daily limit 9,000"}]` |
| different_merchant | Same employee, day and amount at two different hotels, which is not a duplicate | pass |
| grade_word | Grade written Grade 2, meal of 2,700 against the 2,500 limit | fail: `claims[0].findings contains "OVER_DAILY_LIMIT"` got `[]` |
| grade_hyphen_g3 | Grade written G-3, hotel of 15,000 against the 14,000 limit | fail: `claims[0].findings contains "OVER_DAILY_LIMIT"` got `[]` |
