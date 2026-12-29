# Held-out messy inputs: soc2-evidence-check

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill soc2-evidence-check --write`.

## Round 1: 2 of 4 pass

Four evidence logs with the slips real audit trackers have, written and pushed before any fix.

First run, before any fix: 2 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| approved_Y | Approved written Y and TRUE | pass |
| period_words | Quarter written Q3 2026 and Q4-2026 | fail: `summary.readiness_pct eq 100.0` got `0.0` |
| collected_day_first | Collected dates written 08/10/2026 and 09/01/2027 | crash |
| owner_approver_case | Approver is the owner, written in a different case | pass |

## Round 2: 0 of 3 pass

Round 2: three new logs, written and pushed with round 1, before any fix.

First run, before any fix: 0 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| control_id_lower | Control id written cc6.2-ar | fail: `summary.readiness_pct eq 100.0` got `0.0` |
| approver_spaces | Approver is the owner with an extra space | fail: `findings contains "segregation"` got `[]` |
| approved_word_approved | Approved written Approved | fail: `summary.readiness_pct eq 100.0` got `0.0` |
