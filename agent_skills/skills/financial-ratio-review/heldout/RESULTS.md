# Held-out messy inputs: financial-ratio-review

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill financial-ratio-review --write`.

## Round 1: 3 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 3 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| grouped_numbers | Every figure written with thousands commas (25,600) | pass |
| item_labels_title_case | Line items written as people label them (Revenue, COGS, Total Debt) | pass |
| dash_for_nil | Other income for FY2024 written as a dash | pass |

## Round 2: 1 of 2 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 1 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| rupee_marks | Figures written with a rupee mark (₹ 25,600) | fail: `ratios.FY2026.revenue eq 25600.0` got `null`; `review.ratings eq {"gross_margin": "amber", "ebitda_margin": "amber", "pat_margin": "red", "roce": "amber", "current_ratio": "amber", "quick_ratio": "amber", "debt_to_equity": "amber", "net_debt_to_ebitda": "amber", "interest_coverage": "red", "dscr": "amber", "dso_days": "red", "cash_conversion_cycle_days": "red", "cfo_to_ebitda": "red"}` got `null` |
| bom_crlf_blank_lines | Saved from Excel: byte-order mark, Windows line ends, blank lines between blocks | pass |
