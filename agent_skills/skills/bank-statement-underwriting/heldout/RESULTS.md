# Held-out messy inputs: bank-statement-underwriting

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill bank-statement-underwriting --write`.

## Round 1: 5 of 5 pass

Five three-month salary statements in the formats banks really export, written and pushed before any fix.

First run, before any fix: 3 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| indian_grouping | Amounts with Indian digit grouping, 1,42,500.00 | pass |
| two_digit_year | Dates as 01-06-26 with a two-digit year | pass |
| emi_bounce | An EMI returned for insufficient funds, with a charge | pass |
| bank_preamble | Four lines of account details above the header row | pass |
| salary_drift | Salary of slightly different amounts on different days of the month | pass |

Round 1 was used for fixes (two-digit years read; the header row found below account details), so it now counts as seen.

## Round 2: 4 of 4 pass

Round 2: four new statements, written and pushed with round 1, before any fix.

First run, before any fix: 3 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| extra_columns | Reference and value-date columns between the usual ones | pass |
| month_names | Dates written 01 Jun 2026 | pass |
| preamble_and_footer | Account details above the header and closing lines below the data | pass |
| cheque_return | A cheque returned unpaid | pass |

One miss on new files after the fixes: closing lines below the data (End of statement) stop the run instead of being skipped.

Round 2 has since been used to make fixes, so it now counts as seen. Round 3 is the honest number.

## Round 3: 2 of 2 pass

Round 3: two new statements, written and pushed before the round 2 fix.

First run, before any fix: 0 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| summary_footer | A summary block of totals below the transactions | pass |
| page_break_line | A Page 1 of 2 line in the middle of the transactions | pass |

1 of 2 after the fix from round 2. Text lines with no date and no amount (Page 1 of 2) are now skipped and listed; a summary block of totals below the data still stops the run with an error. That fails safe, but it means a common bank format needs the footer cut by hand.

Round 3 has since been used to make a fix, so it now counts as seen. Round 4 is the honest number.

## Round 4: 3 of 3 pass

Round 4: three new statements, written and pushed before the round 3 fix.

First run, before any fix: 2 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| totals_block | A block of totals (opening, debits, credits, closing) below the transactions | pass |
| summary_key_values | A Statement Summary heading and total lines below the transactions | pass |
| impossible_date_with_amount | A transaction with an impossible date (31/02/2026) and an amount, among the others | pass |

3 of 3 after the fix from round 3 (2 of 3 before). A totals block (Opening Balance, Total Debits, Statement Summary) ends the table and is skipped and listed. A transaction with an impossible date and an amount still stops the run, because skipping it could change the income.
