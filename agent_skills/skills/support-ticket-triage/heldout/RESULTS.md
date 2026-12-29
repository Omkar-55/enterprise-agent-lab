# Held-out messy inputs: support-ticket-triage

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill support-ticket-triage --write`.

## Round 1: 5 of 5 pass

Five ticket exports with the timestamp and label slips helpdesk exports have, written and pushed before any fix.

First run, before any fix: 1 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| no_time_zone | created_at with no time zone (2026-12-28 08:40) | pass |
| priority_lower | Priority written p1 | pass |
| tier_caps_space | Tier written 'Enterprise ' with a capital and a trailing space | pass |
| response_before_created | First response logged before the ticket was created | pass |
| utc_timestamp | created_at in UTC (03:10Z is 08:40 IST) | pass |

Round 1 was used for fixes (priority and tier labels matched to the policy ignoring case and spaces; a timestamp with no time zone is read in the policy's zone and reported; a first response before creation is reported), so it now counts as seen.

## Round 2: 4 of 4 pass

Round 2: four new exports, written and pushed with round 1, before any fix.

First run, before any fix: 2 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| priority_space | Priority written 'P2 ' with a trailing space | pass |
| offset_no_colon | Offset written +0530 with no colon | pass |
| response_before_created_2 | First response a day before creation (date typed wrong) | pass |
| day_first_no_zone | created_at written 28-12-2026 08:40 with no zone | pass |

All four new files pass after the fixes.
