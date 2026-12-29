# Held-out messy inputs: customer-health-score

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill customer-health-score --write`.

## Round 1: 3 of 4 pass

Four account exports with the slips real CRM and usage exports have, written and pushed before any fix.

First run, before any fix: 3 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| nps_blank | No NPS response for the account | fail: `accounts[0].missing_data contains "nps"` got `["sentiment"]` |
| champion_yes_words | Champion left written Yes | pass |
| arr_rupees | ARR written ₹48,00,000 | pass |
| renewal_day_first | Renewal date written 15/02/2027 | pass |

## Round 2: 1 of 3 pass

Round 2: three new exports, written and pushed with round 1, before any fix.

First run, before any fix: 1 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| champion_y | Champion left written Y | pass |
| active_over_purchased | More active seats (230) than purchased (200) | fail: `$stdout contains "more active seats"` got `"{\n  \"as_of\": \"2026-12-29\",\n  \"tiers\": {\n    \"green\": {\n      \"accounts\": 1,\n      \"arr\": 4800000.0\n    },\n    \"amber\": {\n      \"accounts\": 0,\n      \"arr\": 0\n   ..."` |
| arr_lakh | ARR written 48 lakh | fail: `$stderr contains "arr"` got `"error: could not convert string to float: '48 lakh'\n"` |
