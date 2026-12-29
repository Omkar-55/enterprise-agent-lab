# Solar drone inspection scenario eval

**dev: 8/9 (89%)**  
**held-out: 6/8 (75%)**  

Pass means every panel is found, every fault is found with the right type, there are no false alarms, low-irradiance flights are marked provisional, and model slips go to review. The held-out set was written and committed with the dev set before any tuning and is never used to tune.

## dev

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| D01 | clean block, no faults | no findings | - | ✅ |
| D02 | hot cell just over the threshold (+9 °C) | A06 hot_cell (confirmed) | - | ✅ |
| D03 | weak bypass diode (+5 °C) | B09 bypass_diode (confirmed) | - | ✅ |
| D04 | string of three panels offline | B04 string_offline (confirmed) | - | ✅ |
| D05 | large glare for the whole flight | no findings | found 0 panels, expected 32; missed hot_cell on A10 | ❌ |
| D06 | fast, uneven drone speed | A04 bypass_diode (confirmed) | - | ✅ |
| D07 | cloud shadow over a hot cell | B07 hot_cell (confirmed) | - | ✅ |
| D08 | low irradiance (580 W/m²) | A12 hot_cell (confirmed); provisional | - | ✅ |
| D09 | model calls a hot cell a reflection | A08 hot_cell (needs review) | - | ✅ |

## held-out

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| H01 | hot cell in a corner cell | B11 hot_cell (confirmed) | - | ✅ |
| H02 | two hot cells side by side and a diode | A05 hot_cell (confirmed), A06 hot_cell (confirmed), B13 bypass_diode (confirmed) | - | ✅ |
| H03 | strong sway and uneven speed | B02 hot_cell (confirmed) | - | ✅ |
| H04 | offline panel at the start of a row | A01 panel_offline (confirmed) | - | ✅ |
| H05 | glare sits where a hot cell passes | no findings | found 0 panels, expected 32; missed hot_cell on A09 | ❌ |
| H06 | hot day, panels at 48 °C | B08 hot_cell (confirmed) | - | ✅ |
| H07 | cloud edge cuts through a panel | A14 hot_cell (confirmed), A13 panel_offline (needs review), B13 panel_offline (needs review) | false alarm: A13 panel_offline, B13 panel_offline | ❌ |
| H08 | two offline panels that aren't neighbours | A05 panel_offline (confirmed), A07 panel_offline (confirmed) | - | ✅ |
