# Held-out messy inputs: data-quality-contract

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill data-quality-contract --write`.

## Round 1: 2 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 2 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| bom_crlf | Extract saved with a byte-order mark and Windows line ends | pass |
| header_spaces | Header written with a space after each comma | fail: `checks_run eq 27` got `14` |
| timestamps_utc_z | Disbursal times written in UTC with a Z | pass |

## Round 2: 0 of 2 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 0 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| trailing_empty_rows | Empty rows (just commas) at the end of the extract | fail: `rows eq 180` got `182` |
| header_upper_case | Header written in capitals (LOAN_ID, CUSTOMER_ID) | fail: `checks_run eq 27` got `12`; `failed[check=primary_key_unique].failed_rows eq 1` got `null` |
