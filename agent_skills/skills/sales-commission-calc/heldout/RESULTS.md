# Held-out messy inputs: sales-commission-calc

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill sales-commission-calc --write`.

## Round 1: 2 of 4 pass

Four deal exports with the slips real CRM exports have, written and pushed before any fix.

First run, before any fix: 2 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| acv_rupees | ACV written ₹10,00,000 | fail: `reps[0].payout eq 80000` got `null` |
| rep_name_space | Rep written 'Isha Kapoor ' with a trailing space | pass |
| type_caps | Deal type written New | pass |
| split_percent_sign | Split written 50% | fail: `reps[0].payout eq 80000` got `null` |

## Round 2: 1 of 3 pass

Round 2: three new exports, written and pushed with round 1, before any fix.

First run, before any fix: 1 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| rep_name_case | Rep written isha kapoor in lower case | fail: `reps[0].payout eq 80000` got `0.0` |
| close_day_first | Close date written 10/11/2026 | pass |
| unknown_type | Deal type written upsell, which the plan does not name | fail: `exceptions contains "upsell"` got `[]` |
