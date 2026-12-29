# Held-out messy inputs: eval-case-writer

**2 of 6 passed.** Six case files as they arrive from people and models: re-saved, wrapped, hand-edited and re-keyed versions of the reviewed refund-assistant set.

The expected results were written before the script was run on these files, and the script was not
changed afterwards to pass them. Regenerate with `python3 harness/heldout_eval.py --skill eval-case-writer --write`.

| Case | What is messy about it | Result |
|---|---|---|
| bom_blank_lines | The reviewed case file saved with a byte-order mark, Windows line endings and blank lines | fail: `cases eq 20` got `null`; `errors eq []` got `null` |
| json_array | The same cases as one pretty-printed JSON array instead of one per line | fail: `cases eq 20` got `null` |
| code_fence | A model's output pasted with its ```json fence still around it | fail: `cases eq 20` got `null` |
| requirement_string | One case gives its requirement as "R1" rather than ["R1"] | pass |
| trailing_comma | A hand-edited line with a trailing comma (invalid JSON) | pass |
| near_duplicate_ids | Two cases whose ids differ only in case and a trailing space | fail: `errors contains "duplicate"` got `[]` |

## What the failures mean

Four real gaps, all of which fail safely with a one-line error or a missed warning, never a crash. A case file saved with a byte-order mark is refused, as is the same set written as one JSON array or still wrapped in a ```json fence from a model's answer; all three should be read. And two ids that differ only in case and a trailing space are not reported as duplicates. The byte-order mark is the cheapest fix and the most common on Windows. No script was changed for these files.
