# Held-out messy inputs: prd-launch-brief

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill prd-launch-brief --write`.

## Round 1: 7 of 7 pass

Seven PRD drafts: the reviewed good example reformatted the ways documents arrive (pasted, numbered, Windows-saved), plus small realistic slips.

First run, before any fix: 4 of 7.

| Case | What is messy about it | Result |
|---|---|---|
| bold_headings | The good PRD pasted from a doc editor, with bold lines instead of markdown headings | pass |
| numbered_headings | The good PRD with numbered headings (## 1. Problem, ## 2. Users) | pass |
| bom_crlf | The good PRD saved with a byte-order mark and Windows line endings | pass |
| synonym_metric_columns | Metrics table headed KPI, Current, Goal, Measured by | pass |
| placeholder_target | One metric target left as TBD | pass |
| user_stories_only | A short PRD whose only user content is a User stories heading | pass |
| empty_file | An empty file | pass |

Three real gaps. A PRD pasted from a doc editor with bold lines for headings scores 0, because sections are found only from markdown headings; that is the most likely way a real draft arrives, so it is the first fix. A metrics table headed KPI, Current, Goal is told it has no baseline or target column. And a User stories heading counts as the users section as well as requirements, so a PRD that never names its user is not told so. No script was changed for these files.

Round 1 has since been used to make fixes (bold lines read as headings, Current and Goal accepted as column names, User stories no longer counted as the users section), so it now counts as seen. Round 2 is the honest number, and it shows those fixes were too narrow.

## Round 2: 1 of 5 pass

Round 2: five new PRD drafts, written before any fix from round 1 was made.

First run, before any fix: 1 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| colon_lines | The good PRD with headings written as plain lines ending in a colon (Problem:) | fail: `score gte 90` got `0` |
| setext | The good PRD with underlined (setext) headings | fail: `score gte 90` got `0` |
| today_target_source | Metrics table headed Metric, Today, Target, Source | fail: `issues not_contains "Metrics table has no"` got `[{"section": "metrics", "severity": "high", "message": "Metrics table has no 'baseline' column", "fix": "Add a table with metric, baseline, target and how it is measured.", "points": 6}]` |
| personas | The users section headed Personas | pass |
| journeys_only | A short PRD whose user content is only a User journeys heading | fail: `sections_found.users eq null` got `"User journeys"` |

Four misses on new files. The round 1 fixes were exact rather than general: bold lines are read as headings, but plain lines ending in a colon and underlined headings are not; Current is accepted for the baseline column but Today is not; and User stories is no longer counted as the users section, but User journeys still is. The next fix should read headings by their shape (a short line on its own) and judge columns by meaning, then be tested on a round 3.

## Round 3: 2 of 8 pass

Round 3: eight new PRD drafts, written and pushed before the round 2 fixes were made.

First run, before any fix: 2 of 8.

| Case | What is messy about it | Result |
|---|---|---|
| caps_lines | The good PRD with headings as ALL CAPS lines and no markdown | fail: `score gte 90` got `0` |
| paren_numbered | The good PRD with headings as plain lines like 1) Problem | fail: `score gte 90` got `0` |
| icon_headings | The good PRD with an emoji before each heading | pass |
| asis_tobe | Metrics table headed KPI, As-is, To-be, Data source | fail: `issues not_contains "Metrics table has no"` got `[{"section": "metrics", "severity": "high", "message": "Metrics table has no 'target' column", "fix": "Add a table with metric, baseline, target and how it is measured.", "points": 6}]` |
| now_target_owner | Metrics table headed Metric, Now, Target by Q2, Owner | fail: `issues not_contains "Metrics table has no"` got `[{"section": "metrics", "severity": "high", "message": "Metrics table has no 'baseline' column", "fix": "Add a table with metric, baseline, target and how it is measured.", "points": 6}]` |
| who_its_for | The users section headed Who it's for | fail: `sections_found.users eq "Who it's for"` got `null` |
| bold_sentence_in_body | A whole-line bold sentence inside the body, which is not a heading | pass |
| user_flows_only | A short PRD whose user content is only a User flows heading | fail: `sections_found.users eq null` got `"User flows"` |
