# Held-out messy inputs: bank-statement-underwriting

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill bank-statement-underwriting --write`.

## Round 1: 3 of 5 pass

Five three-month salary statements in the formats banks really export, written and pushed before any fix.

First run, before any fix: 3 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| indian_grouping | Amounts with Indian digit grouping, 1,42,500.00 | pass |
| two_digit_year | Dates as 01-06-26 with a two-digit year | fail: `period.from eq "2026-06-01"` got `null`; `transactions eq 12` got `null` |
| emi_bounce | An EMI returned for insufficient funds, with a charge | pass |
| bank_preamble | Four lines of account details above the header row | fail: `transactions eq 12` got `null` |
| salary_drift | Salary of slightly different amounts on different days of the month | pass |

## Round 2: 3 of 4 pass

Round 2: four new statements, written and pushed with round 1, before any fix.

First run, before any fix: 3 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| extra_columns | Reference and value-date columns between the usual ones | pass |
| month_names | Dates written 01 Jun 2026 | pass |
| preamble_and_footer | Account details above the header and closing lines below the data | fail: `transactions eq 12` got `null` |
| cheque_return | A cheque returned unpaid | pass |
