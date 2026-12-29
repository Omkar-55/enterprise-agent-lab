# Held-out messy inputs: sales-commission-calc

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill sales-commission-calc --write`.

## Round 1: 4 of 4 pass

Four deal exports with the slips real CRM exports have, written and pushed before any fix.

First run, before any fix: 2 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| acv_rupees | ACV written ₹10,00,000 | pass |
| rep_name_space | Rep written 'Isha Kapoor ' with a trailing space | pass |
| type_caps | Deal type written New | pass |
| split_percent_sign | Split written 50% | pass |

## Round 2: 3 of 3 pass

Round 2: three new exports, written and pushed with round 1, before any fix.

First run, before any fix: 1 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| rep_name_case | Rep written isha kapoor in lower case | pass |
| close_day_first | Close date written 10/11/2026 | pass |
| unknown_type | Deal type written upsell, which the plan does not name | pass |

Round 1 was used for fixes (rupee signs, grouping and 50% read as numbers), so it now counts as seen. Two misses on new files: a rep name in another case is not matched to the rep file, and a deal type the plan does not name is not reported.

Round 2 has since been used to make fixes, so it now counts as seen. Round 3 is the honest number.

## Round 3: 2 of 2 pass

Round 3: two new deal exports, written and pushed before the round 2 fixes.

First run, before any fix: 0 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| rep_caps | Rep written ISHA KAPOOR | pass |
| type_cross_sell | Deal type written cross-sell, which the plan does not name | pass |

2 of 2 after the fixes from round 2 (0 of 2 before): rep names match ignoring case, and a deal type the plan does not name is reported and not credited until someone says which it is. The fixes used word lists (leaver words, deploy words) that the same person also drew on to write round 3, so treat this as new files, not a blind test.
