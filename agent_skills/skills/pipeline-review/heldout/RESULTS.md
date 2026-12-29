# Held-out messy inputs: pipeline-review

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill pipeline-review --write`.

## Round 1: 5 of 5 pass

Five CRM exports with the formatting slips real ones have, written and pushed before any fix.

First run, before any fix: 3 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| rupee_amount | Amount written ₹22,00,000 | pass |
| stage_title_case | Stages written Closed Won and Negotiation | pass |
| forecast_caps | Forecast category written Commit | pass |
| day_first_dates | Close and activity dates written day first | pass |
| owner_trailing_space | Owner written 'Ananya ' in the CRM export | pass |

Round 1 was used for fixes (stage and forecast labels like Closed Won and Commit normalised), so it now counts as seen.

## Round 2: 2 of 4 pass

Round 2: four new exports, written and pushed with round 1, before any fix.

First run, before any fix: 1 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| stage_slash | Stage written Closed/Won and closed-won | pass |
| amount_millions | Amount written 1.8M | fail: `$stderr contains "amount"` got `"error: could not convert string to float: '1.8M'\n"` |
| owner_lower | Owner written ananya, quota file says Ananya | pass |
| next_step_na | Next step written N/A on a commit deal | fail: `deal_issues[deal_id=D-2].flags contains "NO_NEXT_STEP"` got `null` |

Two misses on new files after the fixes: an amount written 1.8M is not handled with a clear error, and a next step written N/A counts as a next step.

## Round 3: 0 of 3 pass

Round 3: three new exports, written and pushed before the round 2 fixes.

First run, before any fix: 0 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| amount_crore | Amount written ₹1.2 Cr | fail: `$stderr contains "amount"` got `"error: could not convert string to float: '\u20b91.2 Cr'\n"` |
| next_step_dash | Next step written as a dash | fail: `deal_issues[deal_id=D-1].flags contains "NO_NEXT_STEP"` got `null` |
| next_step_tbd | Next step written TBD | fail: `deal_issues[deal_id=D-1].flags contains "NO_NEXT_STEP"` got `null` |
