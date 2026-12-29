# Held-out messy inputs: ai-build-buy-wait

Each round's expected results were written, and committed, before the script was run on its files. A round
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
