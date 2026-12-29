# Held-out messy inputs: prd-launch-brief

**4 of 7 passed.** Seven PRD drafts: the reviewed good example reformatted the ways documents arrive (pasted, numbered, Windows-saved), plus small realistic slips.

The expected results were written before the script was run on these files, and the script was not
changed afterwards to pass them. Regenerate with `python3 harness/heldout_eval.py --skill prd-launch-brief --write`.

| Case | What is messy about it | Result |
|---|---|---|
| bold_headings | The good PRD pasted from a doc editor, with bold lines instead of markdown headings | fail: `score gte 90` got `0` |
| numbered_headings | The good PRD with numbered headings (## 1. Problem, ## 2. Users) | pass |
| bom_crlf | The good PRD saved with a byte-order mark and Windows line endings | pass |
| synonym_metric_columns | Metrics table headed KPI, Current, Goal, Measured by | fail: `issues not_contains "Metrics table has no"` got `[{"section": "metrics", "severity": "high", "message": "Metrics table has no 'baseline' column", "fix": "Add a table with metric, baseline, target and how it is measured.", "points": 6}, {"section": "metrics", "severity": "high", "message": "Metrics table has no 'target' column", "fix": "Add a table with metric, baseline, target and how it is measured.", "points": 6}]` |
| placeholder_target | One metric target left as TBD | pass |
| user_stories_only | A short PRD whose only user content is a User stories heading | fail: `sections_found.users eq null` got `"User stories"` |
| empty_file | An empty file | pass |

## What the failures mean

Three real gaps. A PRD pasted from a doc editor with bold lines for headings scores 0, because sections are found only from markdown headings; that is the most likely way a real draft arrives, so it is the first fix. A metrics table headed KPI, Current, Goal is told it has no baseline or target column. And a User stories heading counts as the users section as well as requirements, so a PRD that never names its user is not told so. No script was changed for these files.
