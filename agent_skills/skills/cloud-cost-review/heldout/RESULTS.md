# Held-out messy inputs: cloud-cost-review

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill cloud-cost-review --write`.

## Round 1: 3 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 2 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| cost_dollar_mark | Daily costs written with a currency mark ($390.29) | pass |
| budget_team_case | Budget teams written Payments, Discovery | pass |
| cost_dates_day_first | Billing export dates day first | pass |

Rounds 1 and 2 were both used to make fixes: the skill now reads its inputs through the shared readers in agent_skills/shared/_messy.py (names, codes, dates, times, amounts, yes/no), plus fixes for the misses here. Both rounds now count as seen, so their after-fix scores are on the files the fixes were made from and are not a fresh test.

## Round 2: 2 of 2 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 1 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| resource_words_percent | Attached written No, CPU written 2.1% | pass |
| budget_grouped | Monthly budgets written 21,500 | pass |

Rounds 1 and 2 were both used to make fixes: the skill now reads its inputs through the shared readers in agent_skills/shared/_messy.py (names, codes, dates, times, amounts, yes/no), plus fixes for the misses here. Both rounds now count as seen, so their after-fix scores are on the files the fixes were made from and are not a fresh test.

## Round 3: 2 of 2 pass

Round 3: new slips, written after the fixes from rounds 1 and 2. It was run once, locally, before this push, and nothing has been fixed since. Same method: the expected answer is the clean run's answer.

First run, before any fix: 2 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| budget_headers_title | Budget headers written Team and Monthly Budget | pass |
| resource_type_capitals | Resource types written VM, Disk, Snapshot | pass |

Run once, after the fixes from rounds 1 and 2; no fixes made since. Written by the same person who wrote the fixes, so it is new files rather than a blind test.
