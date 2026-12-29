# Dashboard QA scenario eval

**27/29 scenarios pass (93%)** · wrong numbers that would have been sent: 1 · false blocks: 1

Screenshots are generated fresh on each run; the model's reading is simulated from what was drawn, plus the slips in the last group, so this measures the checks.

| Group | Pass |
|---|---|
| clean | 4/4 |
| tolerance | 3/3 |
| typed-over label | 6/7 |
| truncated axis | 3/3 |
| filter left on | 4/4 |
| stale refresh | 2/2 |
| format bug | 2/2 |
| model slips | 3/4 |

| Case | Scenario | Expected | Got | First finding | |
|---|---|---|---|---|---|
| D-00 | clean, new figures | SEND | SEND |  | ✅ |
| D-01 | screenshot scaled to 60% | SEND | SEND |  | ✅ |
| D-02 | screenshot scaled to 150% | SEND | SEND |  | ✅ |
| D-03 | JPEG quality 35 | SEND | SEND |  | ✅ |
| D-10 | revenue tile 0.3% off (rounding) | SEND | SEND |  | ✅ |
| D-11 | revenue tile 2% off | BLOCK | BLOCK | KPI_MISMATCH | ✅ |
| D-12 | orders tile 900 off | BLOCK | BLOCK | KPI_MISMATCH | ✅ |
| D-20 | North bar drawn 40% short | BLOCK | BLOCK | BAR_HEIGHT_MISMATCH | ✅ |
| D-21 | South bar drawn 40% short | BLOCK | BLOCK | BAR_HEIGHT_MISMATCH | ✅ |
| D-22 | East bar drawn 40% short | BLOCK | BLOCK | BAR_HEIGHT_MISMATCH | ✅ |
| D-23 | West bar drawn 40% short | BLOCK | BLOCK | BAR_HEIGHT_MISMATCH | ✅ |
| D-30 | North bar drawn 12% short | BLOCK | BLOCK | BAR_HEIGHT_MISMATCH | ✅ |
| D-31 | West bar drawn 12% short | BLOCK | BLOCK | BAR_HEIGHT_MISMATCH | ✅ |
| D-32 | South bar drawn 5% short (below the 8% tolerance) | BLOCK | SEND |  | ❌ |
| D-40 | axis starts at 0.2 | FIX | FIX | AXIS_TRUNCATED | ✅ |
| D-41 | axis starts at 0.4 | FIX | FIX | AXIS_TRUNCATED | ✅ |
| D-42 | axis starts at 0.6 | FIX | FIX | AXIS_TRUNCATED | ✅ |
| D-50 | North filtered out | BLOCK | BLOCK | CATEGORY_MISSING | ✅ |
| D-51 | South filtered out | BLOCK | BLOCK | CATEGORY_MISSING | ✅ |
| D-52 | East filtered out | BLOCK | BLOCK | CATEGORY_MISSING | ✅ |
| D-53 | West filtered out | BLOCK | BLOCK | CATEGORY_MISSING | ✅ |
| D-60 | last week's data and period | BLOCK | BLOCK | STALE_PERIOD | ✅ |
| D-61 | new period label, last week's numbers | BLOCK | BLOCK | KPI_MISMATCH | ✅ |
| D-70 | return rate shown 10x too small | BLOCK | BLOCK | KPI_MISMATCH | ✅ |
| D-71 | revenue in lakh, chart in crore (right number) | FIX | FIX | UNIT_INCONSISTENT | ✅ |
| D-80 | model misreads a correct bar label | SEND | BLOCK | BAR_HEIGHT_MISMATCH | ❌ |
| D-81 | model drops the thousands comma | SEND | SEND |  | ✅ |
| D-82 | model adds spaces in the period | SEND | SEND |  | ✅ |
| D-83 | model doesn't report the axis range | SEND | SEND |  | ✅ |

## Known misses

- D-32 (South bar drawn 5% short (below the 8% tolerance)): SEND, expected BLOCK (no finding)
- D-80 (model misreads a correct bar label): BLOCK, expected SEND (BAR_HEIGHT_MISMATCH)

![Some of the harder cases](hard_cases.png)
