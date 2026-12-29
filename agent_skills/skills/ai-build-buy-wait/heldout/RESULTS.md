# Held-out messy inputs: ai-build-buy-wait

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill ai-build-buy-wait --write`.

## Round 1: 5 of 5 pass

Round 1: messy inputs and expected results written from the skill's specification, before the script existed. Pushed before the script's first run on them.

First run, before any fix: 5 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| figures_as_text | Every figure written as people write them (₹6,00,000, 92%, Yes); buy is worth most over 24 months | pass |
| quality_gate | The bought tool scores 85 % against a 90% minimum, so build wins though it is worth less | pass |
| data_residency_words | Data must stay in India (Yes) and the vendor's doesn't (No) | pass |
| missing_figure | Build's cost per task left blank: the script says so rather than treating it as free | pass |
| none_pass | Build launches after the deadline and buy misses the quality bar: no option passes, and it says why | pass |

5 of 5 on the first run. The files and expected results were written from the specification and pushed before the script existed, but the same person then wrote the script, so this is a check that the script does what its specification says, not a blind test.

## Round 2: 5 of 5 pass

Round 2: written blind from SKILL.md, references, assets, examples and one example output, by a helper that did not see the script. Pushed before the script was run on it.

First run, before any fix: 4 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| loose_figures_buy_wins | Figures written loosely ("20,000", ₹12, ₹6,00,000, Rs. 2, 92%, Yes, "3 months", "40%") must read as numbers (SKILL.md Inputs). method.md sums over the 24-month horizon the example output uses: build monthly 20000x(12-2)-80000=120000, net 21x120000-600000=1,920,000, payback month 8; buy 110000/month, net 23x110000-50000=2,480,000, payback month 2; wait-for-build cost 1.2, 136000/month, launch 4+3=7, net 17x136000-600000=1,712,000, payback month 12. Buy leads by 22.6%, not a close call. Crossover 49T=1,540,000 -> about 31,428-31,429 tasks, above it build (lower cost per task). Not differentiating, so no competitor caution. | pass |
| data_residency_gate | Requirements are gates (SKILL.md Rules): the vendor keeps data outside India while the requirement says yes, so buy (net 23x370000-100000=8,410,000) and wait-for-buy (the same vendor tool after the wait, method.md; net 20x410000-100000=8,100,000) both miss a gate and must not be recommended however much they are worth; build (18x200000-2,000,000=1,600,000, payback month 16) is the only option that meets every requirement. | pass |
| deadline_gate_close_call | Wait-for-buy launches at 5+1=6, after launch_by_month 5, so it misses the deadline gate even though it is worth most (18 x 1,44,500 - 60,000=2,541,000). Of the rest, buy 23 x 95,000 - 60,000=2,125,000 leads build 21 x 1,40,000 - 9,00,000=2,040,000 by 85,000 = 4% of the best value, under 5%, so it is a close call (method.md; SKILL.md Rules). The feature is differentiating and a bought tool is recommended, so the competitor caution shows (as in the example output). Crossover 64.5T=2,020,000 -> about 31,317-31,318, above it build; now 30,000. | pass |
| blank_value_per_task | value_per_task_inr is blank. SKILL.md Rules: 'A blank figure is not zero. Ask for it.' Every option's value depends on it, so the run must stop rather than produce a recommendation from a zero, and the message should name the field. | pass |
| wait_inherits_quality_gate | Build is worth most (22x400000-500000=8,300,000) but its 87% is under the 90% bar; waiting for build is the same build started later (method.md), so it misses the same gate despite 19x425000-500000=7,575,000 (launch 3+2=5). Only buy (23x250000-200000=5,550,000, payback month 2) passes, so it is recommended (SKILL.md Rules: gates). Exit cost is noted, not subtracted, as in the example output. | pass |

First run 4 of 5. Real miss: when the most valuable option failed a gate, the close-call check compared the winner with that failed option instead of the best option that passed, so a 4% lead was not called close. Fixed. Fixes were made from this round, so it now counts as seen.
