# Held-out messy inputs: sales-commission-calc

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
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

## Round 4: 5 of 5 pass

Round 4: written blind from SKILL.md, references, assets, examples and example outputs, by a helper that did not see the script. Pushed before the script was run on it.

First run, before any fix: 4 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| proration_dayfirst | Day-first dates (SKILL Inputs): Kavya starts 09/12/2026 = 9 Dec, 23 of 92 days in seat, so quota 60 lakh x 23/92 = 15 lakh (proration by days in seat, as Chitra's 46/92); 18 lakh new credit is 120%: 15 lakh x 8% + 3 lakh x 8% x 1.5 = 1,56,000, plus 2% on a 5 lakh renewal. Farhan's 07/10/2026 deal is 7 Oct, inside the period, at 8%. A month-first misread would push F-7101 and Kavya's start out of the period. | pass |
| cap_hit | 3 crore of new credit on a 60 lakh quota is 500%; uncapped marginal tiers give 4,80,000 + 3,60,000 + 33,60,000 = 42,00,000, far past the plan's cap of 3x target under any reading of target, so the rep is capped and paid less than the uncapped figure (description: cap; comp_plan cap_multiple_of_target 3.0). | pass |
| exceptions_and_clawbacks | Splits adding to 120% (needs approval), a duplicate line, an unknown rep and a September deal outside the period are all exceptions (description; statement_review Before you pay); splits are credited as recorded, never adjusted (Rules), so Anil gets 60% of D-5001 only; a September deal cancelled 45 days later is clawed back at base rate (10 lakh x 8% = 80,000), while one cancelled after 111 days is outside the 90-day window and not clawed back. | pass |
| mixed_currency_stop | A currency column with both INR and USD: the script stops rather than mix currencies (SKILL Inputs), so it exits non-zero and prints no payout. | pass |
| draw_exceeds_earnings | Multi-year kicker applies at 24+ months (comp_plan min_term_months 24): 1% on the 36-month 10 lakh deal = 10,000, none on the 23-month deal; gross = 1,20,000 + 10,000 = 1,30,000; a 2 lakh draw exceeds it, so recovery cannot exceed gross and the payout does not go negative (statement_review Draws: recoverable draw deducted from earned commission; shortfall carried, not paid as negative). Dates written 07-Oct-2026. | pass |

First run 4 of 5. Real miss: a deal closed before the period, and not cancelled, was dropped without a word, though the description promises deals outside the period are listed as exceptions. It is now an exception (check it was paid on an earlier statement), a deal with no close date is too, and a pre-period cancellation outside the clawback window gets a line saying so. Also, a duplicate line no longer counts twice towards the split check. Fixes were made from this round, so it now counts as seen.
