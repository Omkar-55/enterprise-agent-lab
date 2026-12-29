# Downtime report: Line 3 packing (synthetic)

Counts and stop times come from pixels (photo-eye crossing, belt motion, stack light). The model reads the HMI and fault code from two frames per stop; where it disagrees with the pixels, the stop is marked for review. Quality (rejects) is not measured, so OEE here is availability × performance.

| Camera | Units | Availability | Performance | OEE (A×P) | Unplanned downtime | Planned stops |
|---|---|---|---|---|---|---|
| line3_cam_A | 15 | 62% | 100% | 62% | 23s | 0s |
| line3_cam_B | 12 | 72% | 100% | 72% | 13s | 13s |
| line3_cam_C | 16 | 92% | 87% | 80% | 5s | 0s |

![Shift timeline](timeline.png)

## Stops

| Camera | When | Length | Cause (pixels) | Model says | Status | Notes |
|---|---|---|---|---|---|---|
| line3_cam_A | 21-32s | 11s | Jam | Jam | confirmed | - |
| line3_cam_A | 48-60s | 12s | Starved (no infeed) | Starved (no infeed) | confirmed | - |
| line3_cam_B | 15-28s | 13s | Breakdown | Breakdown | confirmed | - |
| line3_cam_B | 40-53s | 13s | Planned stop | Planned stop | confirmed | - |
| line3_cam_C | 47-52s | 5s | Short stop, no reason shown | Jam | needs review | Model says jam, pixel evidence says short_stop |

## Slow running

- line3_cam_C: 8-34s at 70% of rated belt speed

## Maintenance ticket drafts (not sent)

- line3_cam_B at 15s: E-114 Motor overload, 13s down → Maintenance (electrical)
