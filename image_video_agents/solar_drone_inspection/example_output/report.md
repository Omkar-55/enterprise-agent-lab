# Thermal inspection: Block 4 (synthetic)

Panels, temperatures and patterns come from the stitched thermal map (each point is the median of every frame that saw it, so glare moving with the camera drops out). The model reads the HUD and gives a second opinion on each finding; disagreements are marked for review. Work orders are drafts.

| Flight | Panels | Irradiance | Valid | Urgent | High | Medium |
|---|---|---|---|---|---|---|
| flight_01 | 72 | 820 W/m² | yes | 1 | 0 | 2 |
| flight_02 | 72 | 820 W/m² | yes | 0 | 2 | 0 |
| flight_03 | 40 | 520 W/m² | no, provisional | 0 | 1 | 0 |

> ⚠️ flight_03: Irradiance was 520 W/m², under the 600 W/m² minimum for a valid thermal inspection. Findings are provisional; re-fly in stronger sun.

## Findings

| Flight | Panel(s) | Finding | ΔT | Severity | Model | Status | Action |
|---|---|---|---|---|---|---|---|
| flight_01 | A07 | Hot cell (cell row 3, col 4) | +21.7°C | urgent | hot cell | confirmed | Inspect the cell for cracks or shading; replace the module if the hot spot persists |
| flight_01 | A24, A25 | String offline (2 panel(s) uniformly warm) | +5.4°C | medium | string offline | confirmed | Check the string fuse, connectors and the inverter input for this string |
| flight_01 | B15 | Bypass diode (third 3 of 3 warm) | +9.2°C | medium | bypass diode | confirmed | Check the junction box and bypass diodes |
| flight_02 | A30 | Bypass diode (third 1 of 3 warm) | +10.0°C | high | soiling or shadow | needs review | Check the junction box and bypass diodes |
| flight_02 | B03 | Hot cell (cell row 8, col 2) | +12.0°C | high | hot cell | confirmed | Inspect the cell for cracks or shading; replace the module if the hot spot persists |
| flight_03 | A12 | Hot cell (cell row 6, col 5) | +14.8°C | high | hot cell | confirmed | Inspect the cell for cracks or shading; replace the module if the hot spot persists |

![flight_01 map](flight_01_map.png)

![flight_02 map](flight_02_map.png)

![flight_03 map](flight_03_map.png)
