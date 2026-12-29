# Held-out messy inputs: incident-postmortem

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill incident-postmortem --write`.

## Round 1: 2 of 4 pass

Four event exports with the slips real alert, pager and chat exports have, written and pushed before any fix.

First run, before any fix: 2 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| header_title_case | Column names in Title Case | pass |
| type_caps | Event types written in capitals (DEPLOY, ALERT) | fail: `suspected_triggers ne []` got `[]`; `metrics.detected eq "2026-12-18 14:17"` got `null` |
| no_zone_event | One event with no time zone among zoned ones | fail: `$stdout contains "time zone"` got `""` |
| duplicate_alert | The same alert exported twice | pass |

## Round 2: 1 of 3 pass

Round 2: three new exports, written and pushed with round 1, before any fix.

First run, before any fix: 1 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| type_word_deployment | Deploy events written deployment | fail: `suspected_triggers ne []` got `[]` |
| blank_lines | Blank lines between events | pass |
| event_after_resolve_no_zone | An event with no time zone, written day first | fail: `$stdout contains "time zone"` got `""` |
