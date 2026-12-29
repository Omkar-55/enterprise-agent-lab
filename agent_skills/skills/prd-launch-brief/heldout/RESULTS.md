# Held-out messy inputs: prd-launch-brief

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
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

## Round 2: 5 of 5 pass

Round 2: five new PRD drafts, written before any fix from round 1 was made.

First run, before any fix: 1 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| colon_lines | The good PRD with headings written as plain lines ending in a colon (Problem:) | pass |
| setext | The good PRD with underlined (setext) headings | pass |
| today_target_source | Metrics table headed Metric, Today, Target, Source | pass |
| personas | The users section headed Personas | pass |
| journeys_only | A short PRD whose user content is only a User journeys heading | pass |

Four misses on new files. The round 1 fixes were exact rather than general: bold lines are read as headings, but plain lines ending in a colon and underlined headings are not; Current is accepted for the baseline column but Today is not; and User stories is no longer counted as the users section, but User journeys still is. The next fix should read headings by their shape (a short line on its own) and judge columns by meaning, then be tested on a round 3.

Round 2 has since been used to make fixes, so it now counts as seen. Round 3 is the honest number.

## Round 3: 8 of 8 pass

Round 3: eight new PRD drafts, written and pushed before the round 2 fixes were made.

First run, before any fix: 2 of 8.

| Case | What is messy about it | Result |
|---|---|---|
| caps_lines | The good PRD with headings as ALL CAPS lines and no markdown | pass |
| paren_numbered | The good PRD with headings as plain lines like 1) Problem | pass |
| icon_headings | The good PRD with an emoji before each heading | pass |
| asis_tobe | Metrics table headed KPI, As-is, To-be, Data source | pass |
| now_target_owner | Metrics table headed Metric, Now, Target by Q2, Owner | pass |
| who_its_for | The users section headed Who it's for | pass |
| bold_sentence_in_body | A whole-line bold sentence inside the body, which is not a heading | pass |
| user_flows_only | A short PRD whose user content is only a User flows heading | pass |

8 of 8 after the fix that followed round 2 (2 of 8 before it). The fix reads headings by shape rather than by one more format: a short line standing alone after a blank line that names a PRD section counts as a heading whether it ends in a colon, is in capitals, is numbered, has an icon in front or is underlined. Metric columns are judged by meaning (Now, As-is and Today are all a baseline). Headings about flows, stories or journeys no longer count as naming the user. The same person wrote round 3 and the fix, so treat it as new files, not a blind test.
