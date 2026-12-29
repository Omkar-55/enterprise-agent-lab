# Held-out messy inputs: access-review

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill access-review --write`.

## Round 1: 4 of 4 pass

Four access exports with the slips real system and HR exports have, written and pushed before any fix.

First run, before any fix: 1 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| user_id_case | Entitlement user id U2 in capitals, HR says u2 and terminated | pass |
| last_login_day_first | Last login written 20/12/2026 for an active user | pass |
| status_caps | HR status written Terminated with a capital | pass |
| self_approved_case | A grant approved by the same user, ids in different case | pass |

## Round 2: 3 of 3 pass

Round 2: three new exports, written and pushed with round 1, before any fix.

First run, before any fix: 1 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| user_id_spaces | Entitlement user id ' u2 ' with spaces, HR says u2 and terminated | pass |
| status_word_left | HR status written Left | pass |
| never_logged_in | Last login written Never | pass |

Round 1 was used for fixes (user ids matched ignoring case; day-first dates read), so it now counts as seen. Two misses on new files: an HR status of Left is not read as a leaver, and a last login of Never stops the run.

Round 2 has since been used to make fixes, so it now counts as seen. Round 3 is the honest number.

## Round 3: 2 of 2 pass

Round 3: two new exports, written and pushed before the round 2 fixes.

First run, before any fix: 0 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| status_resigned | HR status written Resigned | pass |
| login_na | Last login written N/A | pass |

2 of 2 after the fixes from round 2 (0 of 2 before): leaver words (Left, Resigned, Exited and others) mark a leaver, and Never, N/A or a dash for last login means never logged in. The fixes used word lists (leaver words, deploy words) that the same person also drew on to write round 3, so treat this as new files, not a blind test.
