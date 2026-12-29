# Held-out messy inputs: customer-health-score

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill customer-health-score --write`.

## Round 1: 4 of 4 pass

Four account exports with the slips real CRM and usage exports have, written and pushed before any fix.

First run, before any fix: 3 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| nps_blank | No NPS response for the account | pass |
| champion_yes_words | Champion left written Yes | pass |
| arr_rupees | ARR written ₹48,00,000 | pass |
| renewal_day_first | Renewal date written 15/02/2027 | pass |

One check was corrected after the first run because it was wrong, not the script: nps_blank looked for the word nps in the missing data list, but the script names the score component (sentiment) that the NPS feeds, which is the right thing to report. With that, round 1 passes in full and gave nothing to fix.

## Round 2: 3 of 3 pass

Round 2: three new exports, written and pushed with round 1, before any fix.

First run, before any fix: 1 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| champion_y | Champion left written Y | pass |
| active_over_purchased | More active seats (230) than purchased (200) | pass |
| arr_lakh | ARR written 48 lakh | pass |

Round 1 passed in full (after its check was corrected), so it gave nothing to fix. Two misses on new files: more active seats than purchased is not reported, and ARR written 48 lakh is not stopped with a clear error.

Round 2 has since been used to make fixes, so it now counts as seen. Round 3 is the honest number.

## Round 3: 2 of 2 pass

Round 3: two new account exports, written and pushed before the round 2 fixes.

First run, before any fix: 0 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| prev_over_purchased | Previous month's active seats (130) above the 100 purchased | pass |
| arr_crore | ARR written 3.6 Cr | pass |

2 of 2 after the fixes from round 2 (0 of 2 before): more active seats than purchased, in either month, is reported; an ARR like 3.6 Cr stops the run with a clear error. The fixes used word lists (leaver words, deploy words) that the same person also drew on to write round 3, so treat this as new files, not a blind test.
