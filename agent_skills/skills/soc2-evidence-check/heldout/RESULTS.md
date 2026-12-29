# Held-out messy inputs: soc2-evidence-check

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill soc2-evidence-check --write`.

## Round 1: 4 of 4 pass

Four evidence logs with the slips real audit trackers have, written and pushed before any fix.

First run, before any fix: 2 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| approved_Y | Approved written Y and TRUE | pass |
| period_words | Quarter written Q3 2026 and Q4-2026 | pass |
| collected_day_first | Collected dates written 08/10/2026 and 09/01/2027 | pass |
| owner_approver_case | Approver is the owner, written in a different case | pass |

Round 1 was used for fixes (period labels like Q3 2026 read; day-first collected dates read; a bad date now stops with a one-line error instead of a crash), so it now counts as seen.

## Round 2: 3 of 3 pass

Round 2: three new logs, written and pushed with round 1, before any fix.

First run, before any fix: 0 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| control_id_lower | Control id written cc6.2-ar | pass |
| approver_spaces | Approver is the owner with an extra space | pass |
| approved_word_approved | Approved written Approved | pass |

All three missed on new files after the round 1 fixes: a control id in lower case is not matched, an approver written with an extra space is not seen as the owner, and Approved is not read as approved. Round 2 is now used for fixes, and round 3 measures them.

Round 2 has since been used to make fixes, so it now counts as seen. Round 3 is the honest number.

## Round 3: 2 of 3 pass

Round 3: three new logs, written and pushed before the round 2 fixes.

First run, before any fix: 0 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| control_id_spacing | Control id written 'CC7.2 - VULN' with spaces | pass |
| approver_trailing_dot | Approver is the owner, written 'Sara Lim.' | pass |
| approved_signed_off | Approved written Signed off | fail: `summary.readiness_pct eq 100.0` got `0.0` |

2 of 3 after the fixes from round 2 (0 of 3 before): control ids match ignoring case and spaces, and names are compared ignoring case, punctuation and extra spaces. The one miss fails safe: Signed off is not on the list of approval words, so the evidence is reported as not approved rather than passed.
