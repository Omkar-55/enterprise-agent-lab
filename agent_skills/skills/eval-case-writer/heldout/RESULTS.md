# Held-out messy inputs: eval-case-writer

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill eval-case-writer --write`.

## Round 1: 6 of 6 pass

Six case files as they arrive from people and models: re-saved, wrapped, hand-edited and re-keyed versions of the reviewed refund-assistant set.

First run, before any fix: 2 of 6.

| Case | What is messy about it | Result |
|---|---|---|
| bom_blank_lines | The reviewed case file saved with a byte-order mark, Windows line endings and blank lines | pass |
| json_array | The same cases as one pretty-printed JSON array instead of one per line | pass |
| code_fence | A model's output pasted with its ```json fence still around it | pass |
| requirement_string | One case gives its requirement as "R1" rather than ["R1"] | pass |
| trailing_comma | A hand-edited line with a trailing comma (invalid JSON) | pass |
| near_duplicate_ids | Two cases whose ids differ only in case and a trailing space | pass |

Four real gaps, all of which fail safely with a one-line error or a missed warning, never a crash. A case file saved with a byte-order mark is refused, as is the same set written as one JSON array or still wrapped in a ```json fence from a model's answer; all three should be read. And two ids that differ only in case and a trailing space are not reported as duplicates. The byte-order mark is the cheapest fix and the most common on Windows. No script was changed for these files.

Round 1 has since been used to make fixes (byte-order mark, JSON arrays and fenced answers are read; ids that differ only in case or spaces are reported), so it now counts as seen. Round 2 is the honest number.

## Round 2: 5 of 5 pass

Round 2: five new case files, written before any fix from round 1 was made.

First run, before any fix: 1 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| bom_lf | Byte-order mark with Unix line endings | pass |
| one_line_array | All cases as a JSON array on one line | pass |
| fence_with_prose | A model's answer: a sentence, a bare ``` fence around the cases, and a closing sentence | pass |
| case_duplicate | Two ids that differ only in case | pass |
| comma_line5 | A trailing comma on line 5 | pass |
