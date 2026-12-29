# Held-out messy inputs: demand-forecast-backtest

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill demand-forecast-backtest --write`.

## Round 1: 1 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 1 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| forecast_sku_lower | Forecast file SKUs in lower case (sku-a) | fail: `portfolio eq {"items": 6, "wape_pct": 15.9, "value_weighted_wape_pct": 21.5, "bias_pct": -2.9, "naive_wape_pct": 6.1, "fva_points": -9.8}` got `{"items": 6, "wape_pct": null, "value_weighted_wape_pct": null, "bias_pct": null, "naive_wape_pct": null, "fva_points": null}`; `focus_order eq ["SKU-C", "SKU-B", "SKU-D", "SKU-E", "SKU-A", "SKU-F"]` got `[]` |
| weeks_day_first | Weeks written day first in both files | fail: `portfolio eq {"items": 6, "wape_pct": 15.9, "value_weighted_wape_pct": 21.5, "bias_pct": -2.9, "naive_wape_pct": 6.1, "fva_points": -9.8}` got `{"items": 6, "wape_pct": 15.9, "value_weighted_wape_pct": 21.5, "bias_pct": -2.9, "naive_wape_pct": 12.7, "fva_points": -3.2}` |
| actual_na | One actual written n/a | pass |

## Round 2: 2 of 2 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 2 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| grouped_numbers | Actuals and forecasts written 1,021 | pass |
| headers_capitals | Headers written Week, SKU, Actual, Forecast | pass |
