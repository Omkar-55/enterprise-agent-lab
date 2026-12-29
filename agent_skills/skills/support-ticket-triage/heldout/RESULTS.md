# Held-out messy inputs: support-ticket-triage

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill support-ticket-triage --write`.

## Round 1: 1 of 5 pass

Five ticket exports with the timestamp and label slips helpdesk exports have, written and pushed before any fix.

First run, before any fix: 1 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| no_time_zone | created_at with no time zone (2026-12-28 08:40) | fail: `$stdout contains "zone"` got `"{\n  \"valid\": true,\n  \"now\": \"2026-12-28T10:00:00+05:30\",\n  \"counts\": {\n    \"breached\": 1,\n    \"at_risk\": 0,\n    \"ok\": 0,\n    \"met\": 0,\n    \"missed\": 0,\n    \"ope..."` |
| priority_lower | Priority written p1 | fail: `valid eq true` got `false`; `page_oncall contains "T-2"` got `null` |
| tier_caps_space | Tier written 'Enterprise ' with a capital and a trailing space | fail: `valid eq true` got `false`; `queue[0].target_minutes eq 30` got `null` |
| response_before_created | First response logged before the ticket was created | fail: `$stdout contains "before"` got `"{\n  \"valid\": true,\n  \"now\": \"2026-12-28T10:00:00+05:30\",\n  \"counts\": {\n    \"breached\": 0,\n    \"at_risk\": 0,\n    \"ok\": 0,\n    \"met\": 1,\n    \"missed\": 0,\n    \"ope..."` |
| utc_timestamp | created_at in UTC (03:10Z is 08:40 IST) | pass |

## Round 2: 2 of 4 pass

Round 2: four new exports, written and pushed with round 1, before any fix.

First run, before any fix: 2 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| priority_space | Priority written 'P2 ' with a trailing space | pass |
| offset_no_colon | Offset written +0530 with no colon | pass |
| response_before_created_2 | First response a day before creation (date typed wrong) | fail: `$stdout contains "before"` got `"{\n  \"valid\": true,\n  \"now\": \"2026-12-28T10:00:00+05:30\",\n  \"counts\": {\n    \"breached\": 0,\n    \"at_risk\": 0,\n    \"ok\": 0,\n    \"met\": 1,\n    \"missed\": 0,\n    \"ope..."` |
| day_first_no_zone | created_at written 28-12-2026 08:40 with no zone | fail: `$stdout contains "zone"` got `"{\n  \"valid\": true,\n  \"now\": \"2026-12-28T10:00:00+05:30\",\n  \"counts\": {\n    \"breached\": 1,\n    \"at_risk\": 0,\n    \"ok\": 0,\n    \"met\": 0,\n    \"missed\": 0,\n    \"ope..."` |
