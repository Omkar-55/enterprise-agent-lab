---
name: demand-forecast-backtest
description: Backtests demand or sales forecasts against actuals per item and for the portfolio - WAPE and value-weighted WAPE, MAPE with zero-actual periods handled, bias, tracking signal, forecast value added against a naive forecast, error drift over the window and the demand class (smooth, intermittent, erratic, lumpy) - then ranks items by the value of their error and says what to fix for each. Use when a user shares forecast and actual sales, demand or volume history and asks how accurate the forecast is, which items or SKUs to fix first, whether the planning process adds value, or for a forecast accuracy, S&OP or demand planning review. For stock-outs and late purchase orders today, use supply-chain-exceptions.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: demand-planning
---

# Demand forecast backtest

Planners argue about accuracy with numbers that cannot be compared: MAPE on
spare parts, bias without WAPE, no naive baseline. This skill computes the
standard set the same way every time and points at the items worth fixing.

## Inputs

- `actuals.csv`: period, item, actual. Give history from before the backtest
  window too, because the naive forecast uses last period's actual. The
  columns can also be named week, date or month, and sku or product.
- `forecasts.csv`: period, item, forecast. Use the forecast as it stood at the
  planning lag the business uses, for example one week ahead.
- Optional `items.csv`: item, description, unit_cost. With it, items are
  ranked by error value.
- `assets/backtest_policy.json`: alert thresholds.

## Steps

1. Run:
   ```bash
   python3 scripts/backtest.py actuals.csv forecasts.csv --items items.csv --format md
   ```
2. Read [references/reading_a_backtest.md](references/reading_a_backtest.md).
3. Deliver:
   - the portfolio line: WAPE, value-weighted WAPE, bias and FVA;
   - the items in focus order, each with its flags in plain words and one
     action;
   - which items to judge differently (intermittent, new items), so the team
     stops chasing MAPE on them.

## Rules

- Never report MAPE alone, and never MAPE for intermittent items.
- Say how many periods the backtest covers. Under 8, call the result
  indicative.
- Name likely causes, such as an override or a missed trend, as questions for
  the planner, not as facts.

## Example

`examples/` has 13 weeks of synthetic history and 12 weeks of forecasts for six
items.

- **Portfolio:** WAPE is 15.9%, against 6.1% for a naive forecast, so the
  process is losing 9.8 points.
- **Protein bar:** under-forecast by 35%. Demand is trending up while the
  forecast stays flat. It accounts for most of the error value.
- **Shampoo:** over-forecast by 25% every week.
- **Pump seal kit:** an intermittent spare part. Judge it on availability,
  not on percentages.
- **Oat milk:** a new item with short history.
