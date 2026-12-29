# Held-out messy inputs: collections-prioritiser

Each round's expected results were written, and committed, before the script was run on its files. A round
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

## Round 2: 1 of 4 pass

Round 2: four new exports, written and pushed with round 1, before any fix.

First run, before any fix: 1 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| dispute_word_disputed | Disputed written as Disputed and y | fail: `dispute_queue contains "J-1"` got `[{"invoice_id": "J-2", "amount": 10000.0, "days_overdue": 29, "customer_id": "C-12"}]` |
| overpaid | One invoice paid more than its amount | fail: `$stdout contains "overpaid"` got `"{\n  \"as_of\": \"2026-12-29\",\n  \"total_open\": 20000.0,\n  \"aging\": {\n    \"current\": 0.0,\n    \"1-30\": 20000.0,\n    \"31-60\": 0.0,\n    \"61-90\": 0.0,\n    \"90+\": 0.0\n  }..."` |
| customer_id_case | Invoice says c-12, the customer file says C-12 | fail: `worklist[0].name eq "Granite Works"` got `""` |
| contact_day_first | Last contact written 27/12/2026, two days ago | pass |

Three misses on new files, none found by round 1. Disputed written as the word Disputed is not read as disputed; an overpaid invoice is not reported; and a customer id in a different case from the customer file is not matched. Round 2 is now used for fixes, and round 3 measures them.

## Round 3: 0 of 3 pass

Round 3: three new exports, written and pushed before the round 2 fixes.

First run, before any fix: 0 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| in_dispute | Disputed column says In dispute | fail: `dispute_queue contains "K-1"` got `[]` |
| overpaid_2 | Customer paid 30,000 on a 25,000 invoice | fail: `$stdout contains "overpaid"` got `"{\n  \"as_of\": \"2026-12-29\",\n  \"total_open\": 50000.0,\n  \"aging\": {\n    \"current\": 0.0,\n    \"1-30\": 0.0,\n    \"31-60\": 50000.0,\n    \"61-90\": 0.0,\n    \"90+\": 0.0\n  }..."` |
| id_lower_spaces | Invoice customer id written ' c-22 ' | fail: `worklist[0].name eq "Oakline Builders"` got `""` |
