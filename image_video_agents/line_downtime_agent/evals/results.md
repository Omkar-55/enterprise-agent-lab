# Line downtime scenario eval

**20/21 clips pass (95%)**

Each clip is rendered fresh with known truth. Pass means the unit count is exact, every stop is found with the right cause and fault code, there are no false stops, and any model slip is marked for review.

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| E01 | clean hour slice, no stops | 20 units; no stops | - | ✅ |
| E02 | short jam, 7 s | 19 units; jam 21-29s (confirmed) | - | ✅ |
| E03 | long jam, the queue reaches the infeed | 17 units; jam 15-38s (confirmed) | - | ✅ |
| E04 | infeed runs empty for 12 s | 16 units; starved 24-36s (confirmed) | - | ✅ |
| E05 | photo-eye fault E-207 | 16 units; breakdown 21-33s (confirmed) | - | ✅ |
| E06 | changeover | 15 units; planned_stop 27-42s (confirmed) | - | ✅ |
| E07 | 3 s pause: too short to count as a stop | 19 units; no stops | - | ✅ |
| E08 | belt at 60% speed for 30 s | 16 units; no stops | - | ✅ |
| E09 | belt at 45% speed for 30 s: slow, not a string of stops | 14 units; no stops | - | ✅ |
| E10 | dim camera (65% brightness) and a jam | 19 units; jam 21-32s (confirmed) | - | ✅ |
| E11 | person in hi-vis walks past the photo-eye | 20 units; no stops | - | ✅ |
| E12 | stack light dead during a motor fault | 16 units; breakdown 18-30s (confirmed) | - | ✅ |
| E13 | jam, then a fault 6 s later | 16 units; jam 12-22s (confirmed), breakdown 28-37s (confirmed) | - | ✅ |
| E14 | model calls a breakdown a planned stop | 16 units; breakdown 21-33s (needs review) | - | ✅ |
| E15 | model invents fault code E-999 | 16 units; breakdown 21-33s (needs review) | - | ✅ |
| E16 | starved right after a changeover | 14 units; planned_stop 15-25s (confirmed), starved 34-43s (confirmed) | - | ✅ |
| E17 | person walks past while a jam's queue is released | 19 units; jam 21-32s (confirmed) | - | ✅ |
| E18 | very dim camera (45% brightness) | 17 units; starved 30-39s (confirmed) | - | ✅ |
| E19 | belt crawling at 30% speed for 20 s | 16 units; no stops | - | ✅ |
| E21 | new SKU in white cartons | 0 units; starved 0-60s (needs review) | counted 0 units, truth 19; jam called starved; warned: no cartons recognised | ❌ |
| E20 | changeover with the stack light dead | 16 units; planned_stop 21-35s (confirmed) | - | ✅ |

## Known misses

- E21 (new SKU in white cartons): counted 0 units, truth 19; jam called starved; warned: no cartons recognised
