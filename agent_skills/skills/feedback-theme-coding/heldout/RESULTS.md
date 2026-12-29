# Held-out messy inputs: feedback-theme-coding

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill feedback-theme-coding --write`.

## Round 1: 1 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 1 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| themes_comma_separated | Themes separated by commas (pricing, reporting) | fail: `coded_pct eq 97.6` got `80.5`; `themes[theme=pricing].responses eq 15` got `11` |
| themes_capitalised | Themes written Pricing;Reporting | pass |
| nps_out_of_ten | Scores written 9/10 | fail: `overall_nps eq -41.5` got `null`; `coded_pct eq 97.6` got `null` |

## Round 2: 0 of 2 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 0 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| response_id_lower | Coding file response ids in lower case (r001) | fail: `coded_pct eq 97.6` got `0.0`; `themes[theme=pricing].responses eq 15` got `0` |
| theme_labels | Coding uses the codebook labels (Price and plans) instead of keys | fail: `coded_pct eq 97.6` got `14.6`; `themes[theme=pricing].responses eq 15` got `0` |
