# Held-out messy inputs: release-notes-writer

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill release-notes-writer --write`.

## Round 1: 3 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 1 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| labels_capitalised | Labels written Bug, Feature, Customer-Facing | pass |
| note_marker_case | Marker written "release note -" in lower case | pass |
| number_with_hash | PR numbers written as text ("#812") | pass |

Rounds 1 and 2 were both used to make fixes: the skill now reads its inputs through the shared readers in agent_skills/shared/_messy.py (names, codes, dates, times, amounts, yes/no), plus fixes for the misses here. Both rounds now count as seen, so their after-fix scores are on the files the fixes were made from and are not a fresh test.

## Round 2: 2 of 2 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 2 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| merged_day_first | Merge dates written day first | pass |
| body_crlf | PR bodies with Windows line ends | pass |

Rounds 1 and 2 were both used to make fixes: the skill now reads its inputs through the shared readers in agent_skills/shared/_messy.py (names, codes, dates, times, amounts, yes/no), plus fixes for the misses here. Both rounds now count as seen, so their after-fix scores are on the files the fixes were made from and are not a fresh test.

## Round 3: 2 of 2 pass

Round 3: new slips, written after the fixes from rounds 1 and 2. It was run once, locally, before this push, and nothing has been fixed since. Same method: the expected answer is the clean run's answer.

First run, before any fix: 0 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| labels_prefixed | Labels written with a prefix (type: bug, type: feature) | pass |
| marker_hyphenated | Marker written Release-note: | pass |

Run once, after the fixes from rounds 1 and 2; no fixes made since. Written by the same person who wrote the fixes, so it is new files rather than a blind test. Both misses are open. Labels with a prefix (type: bug) are not read, so the two breaking changes and the fix land under Improved: a reader could miss a breaking change, so this one would mislead. The marker Release-note: is not read either; that one fails safe, because every PR without a note is listed in warnings for its author. Round 3 is now used for fixes, so it counts as seen; round 4 will measure those fixes.

## Round 4: 3 of 3 pass

Round 4: written before the fixes from round 3, and run once before this push and before any fix. Same method: the expected answer is the clean run's answer.

First run, before any fix: 0 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| labels_slash_prefix | Labels written kind/bug, kind/breaking, area/customer-facing | pass |
| labels_emoji_and_words | Labels written ⚠️ Breaking Change, 🐛 Bug, ✨ Feature | pass |
| marker_title_hyphen | Marker written Release-Note - | pass |

3 of 3 after the fixes from round 3 (0 of 3 before): labels are read by meaning, so a prefix (type: or kind/), an emoji or words like Breaking Change no longer hide which section a PR belongs in, and the note marker may be written with a hyphen. The same person wrote round 4 and the fixes, so it is new files rather than a blind test.
