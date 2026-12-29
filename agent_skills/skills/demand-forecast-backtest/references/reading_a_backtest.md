# Reading a forecast backtest

| Measure | What it tells you | Watch out for |
|---|---|---|
| WAPE | Total absolute error as a share of total actuals. The headline accuracy number. | Dominated by high-volume items; also look at the value-weighted WAPE. |
| MAPE | Average percentage error per period. | Undefined when actuals are zero and huge when they are small. Do not use it for intermittent items. |
| Bias | Total forecast minus total actual, as a share of actuals. | A small bias can hide big errors that cancel out. Read it with WAPE. |
| Tracking signal | Running error divided by average absolute error. Beyond plus or minus 4 means the error is systematic, not noise. | Needs at least 6 to 8 periods. |
| FVA | Naive WAPE minus model WAPE, in points. Positive means the forecast process adds value. | A negative FVA means a planner would do better copying last period. |
| Demand class | Smooth, intermittent (many zero periods), erratic (volatile sizes) or lumpy (both). | Intermittent and lumpy items need a different method (Croston-type, or a safety-stock policy), not a tuned model. |

## Turning flags into actions

- **OVER_FORECAST or UNDER_FORECAST:** the error has a direction. Look for a
  manual override, a promotion that was planned but did not happen, a stale
  price, or a trend the model missed. Excess stock or lost sales follow.
- **ERROR_DRIFTING:** the error changed between the start and the end of the
  window. Usually it means a trend or a level shift the model has not picked up.
- **WORSE_THAN_NAIVE:** question the overrides and the model for that item
  before any other tuning.
- **INTERMITTENT_DEMAND:** judge the item on stock availability and WAPE over
  longer buckets (monthly), not on weekly percentages.
- **SHORT_HISTORY:** new item. Use an analogue item or a judgement forecast
  with a review date.

Start with the items that have the biggest error value (error units times unit
cost). They are where accuracy turns into money.
