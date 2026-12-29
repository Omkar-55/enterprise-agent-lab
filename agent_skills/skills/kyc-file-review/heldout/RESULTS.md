# Held-out messy inputs: kyc-file-review

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill kyc-file-review --write`.

## Round 1: 1 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 1 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| doc_type_words | Document types written Aadhaar Card, PAN Card, Photo | fail: `counts eq {"complete": 1, "action_needed": 1, "blocked": 4}` got `{"complete": 0, "action_needed": 0, "blocked": 6}`; `files[customer_id=CU-201].status eq "complete"` got `"blocked"` |
| dates_day_first | Dates of birth, expiry and last KYC written day first | fail: `counts eq {"complete": 1, "action_needed": 1, "blocked": 4}` got `null`; `files[customer_id=CU-201].status eq "complete"` got `null` |
| verified_words | Verified written Yes and No | pass |

## Round 2: 1 of 2 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 1 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| risk_segment_case | Risk written High, segment written Individual | fail: `counts eq {"complete": 1, "action_needed": 1, "blocked": 4}` got `null`; `files[customer_id=CU-201].status eq "complete"` got `null` |
| names_capitals | Names on documents written in capitals | pass |
