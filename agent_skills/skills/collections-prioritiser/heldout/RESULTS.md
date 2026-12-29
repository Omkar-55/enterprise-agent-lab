# Held-out messy inputs: collections-prioritiser

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill collections-prioritiser --write`.

## Round 1: 5 of 5 pass

Five receivables exports with the slips real AR ledgers have, written and pushed before any fix.

First run, before any fix: 5 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| rupee_partial | Amounts with Rs. and lakh grouping, part paid | pass |
| dispute_words | Disputed written Y, Yes and TRUE by different people | pass |
| blank_due_date | One invoice has no due date | pass |
| unknown_customer | An invoice for a customer missing from the customer file | pass |
| fully_paid | A fully paid invoice still in the export | pass |

Round 1 passed in full, so it gave nothing to fix.

## Round 2: 4 of 4 pass

Round 2: four new exports, written and pushed with round 1, before any fix.

First run, before any fix: 1 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| dispute_word_disputed | Disputed written as Disputed and y | pass |
| overpaid | One invoice paid more than its amount | pass |
| customer_id_case | Invoice says c-12, the customer file says C-12 | pass |
| contact_day_first | Last contact written 27/12/2026, two days ago | pass |

Three misses on new files, none found by round 1. Disputed written as the word Disputed is not read as disputed; an overpaid invoice is not reported; and a customer id in a different case from the customer file is not matched. Round 2 is now used for fixes, and round 3 measures them.

Round 2 has since been used to make fixes, so it now counts as seen. Round 3 is the honest number.

## Round 3: 3 of 3 pass

Round 3: three new exports, written and pushed before the round 2 fixes.

First run, before any fix: 0 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| in_dispute | Disputed column says In dispute | pass |
| overpaid_2 | Customer paid 30,000 on a 25,000 invoice | pass |
| id_lower_spaces | Invoice customer id written ' c-22 ' | pass |

3 of 3 after the fixes from round 2 (0 of 3 before): any disputed value containing dispute counts, and one it cannot place stops the run; overpaid invoices are reported, not netted; customer ids match ignoring case and spaces.
