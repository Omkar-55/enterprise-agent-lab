# Held-out messy inputs: incident-postmortem

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill incident-postmortem --write`.

## Round 1: 4 of 4 pass

Four event exports with the slips real alert, pager and chat exports have, written and pushed before any fix.

First run, before any fix: 2 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| header_title_case | Column names in Title Case | pass |
| type_caps | Event types written in capitals (DEPLOY, ALERT) | pass |
| no_zone_event | One event with no time zone among zoned ones | pass |
| duplicate_alert | The same alert exported twice | pass |

The time-zone check in this round was corrected after the first run of round 1: it looked only at the normal output, but the script reports a missing time zone as an error and stops, which is a safe answer. It now looks at both outputs.

## Round 2: 1 of 3 pass

Round 2: three new exports, written and pushed with round 1, before any fix.

First run, before any fix: 1 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| type_word_deployment | Deploy events written deployment | fail: `suspected_triggers ne []` got `[]` |
| blank_lines | Blank lines between events | pass |
| event_after_resolve_no_zone | An event with no time zone, written day first | fail: `$output contains "time zone"` got `"error: Invalid isoformat string: '18/12/2026 15:40'\n"` |

The time-zone check in this round was corrected after the first run of round 1: it looked only at the normal output, but the script reports a missing time zone as an error and stops, which is a safe answer. It now looks at both outputs.

Round 1 was used for a fix (event types read ignoring case), so it now counts as seen. Two misses on new files: deployment is not read as a deploy, so the suspected trigger is missed; and a day-first timestamp with no zone stops the run with an unclear error rather than saying the zone is missing.

## Round 3: 1 of 2 pass

Round 3: two new event exports, written and pushed before the round 2 fixes.

First run, before any fix: 1 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| type_release | Deploy events written Release | fail: `suspected_triggers ne []` got `[]` |
| space_no_zone | An event written 2026-12-18 15:40 with no zone | pass |
