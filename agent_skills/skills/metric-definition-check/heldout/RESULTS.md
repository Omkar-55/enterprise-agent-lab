# Held-out messy inputs: metric-definition-check

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill metric-definition-check --write`.

## Round 1: 3 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 1 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| pasted_in_fences | Correct query pasted inside ```sql fences | pass |
| bom_crlf | Correct query saved with a byte-order mark and Windows line ends | pass |
| trailing_comment | Correct query with a comment after the semicolon | pass |

Rounds 1 and 2 were both used to make fixes: the skill now reads its inputs through the shared readers in agent_skills/shared/_messy.py (names, codes, dates, times, amounts, yes/no), plus fixes for the misses here. Both rounds now count as seen, so their after-fix scores are on the files the fixes were made from and are not a fresh test.

## Round 2: 2 of 2 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 2 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| double_semicolon | Correct query ending ;; with blank lines | pass |
| lower_case_keywords | Correct query written in lower case | pass |

Rounds 1 and 2 were both used to make fixes: the skill now reads its inputs through the shared readers in agent_skills/shared/_messy.py (names, codes, dates, times, amounts, yes/no), plus fixes for the misses here. Both rounds now count as seen, so their after-fix scores are on the files the fixes were made from and are not a fresh test.
