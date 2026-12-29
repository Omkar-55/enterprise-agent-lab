# Held-out messy inputs: workforce-roster-check

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill workforce-roster-check --write`.

## Round 1: 0 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 0 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| times_am_pm | Shift times written 6:00 AM and 2:00 PM | fail: `overtime_cost_total eq 6240.0` got `null`; `violations eq [{"employee_id": "E03", "name": "Imran", "code": "NO_WEEKLY_OFF", "detail": "7 consecutive working days (max 6)"}, {"employee_id": "E03", "name": "Imran", "code": "WEEKLY_HOURS", "detail": "56 h in week 2027-W01 (limit 48)"}, {"employee_id": "E05", "name": "Joseph", "code": "DAILY_HOURS", "detail": "16 h on 2027-01-08 (limit 9)"}, {"employee_id": "E05", "name": "Joseph", "code": "SHORT_REST", "detail": "8 h rest between 2027-01-08 evening and 2027-01-09 morning (min 11)"}, {"employee_id": "E05", "name": "Joseph", "code": "WEEKLY_HOURS", "detail": "56 h in week 2027-W01 (limit 48)"}]` got `null` |
| employee_id_lower | Roster employee ids in lower case (e01) | fail: `unknown_employees eq []` got `["e01", "e02", "e03", "e04", "e05", "e06", "e07", "e08", "e09", "e10", "e11", "e12", "e13", "e14"]`; `overtime_cost_total eq 6240.0` got `0.0` |
| dates_day_first | Roster dates day first (04/01/2027) | fail: `overtime_cost_total eq 6240.0` got `null`; `violations eq [{"employee_id": "E03", "name": "Imran", "code": "NO_WEEKLY_OFF", "detail": "7 consecutive working days (max 6)"}, {"employee_id": "E03", "name": "Imran", "code": "WEEKLY_HOURS", "detail": "56 h in week 2027-W01 (limit 48)"}, {"employee_id": "E05", "name": "Joseph", "code": "DAILY_HOURS", "detail": "16 h on 2027-01-08 (limit 9)"}, {"employee_id": "E05", "name": "Joseph", "code": "SHORT_REST", "detail": "8 h rest between 2027-01-08 evening and 2027-01-09 morning (min 11)"}, {"employee_id": "E05", "name": "Joseph", "code": "WEEKLY_HOURS", "detail": "56 h in week 2027-W01 (limit 48)"}]` got `null` |

## Round 2: 1 of 2 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 1 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| skills_words | Skills written Forklift, First Aid | fail: `coverage_gaps eq [{"date": "2027-01-07", "location": "BLR-DC1", "shift": "morning", "on_shift": ["E02", "E03", "E05", "E06"], "missing": ["4 staff, need 5", "0 with first_aid, need 1"]}, {"date": "2027-01-09", "location": "BLR-DC1", "shift": "evening", "on_shift": ["E08", "E09", "E11"], "missing": ["3 staff, need 4", "1 with forklift, need 2"]}]` got `[{"date": "2027-01-04", "location": "BLR-DC1", "shift": "morning", "on_shift": ["E01", "E03", "E04", "E05", "E06"], "missing": ["0 with forklift, need 2", "0 with first_aid, need 1"]}, {"date": "2027-` |
| rate_rupee | Hourly rate written ₹220 | pass |
