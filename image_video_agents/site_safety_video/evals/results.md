# Site safety scenario eval

**14/15 scenarios pass (93%)** · near misses missed: 1

Clips are rendered fresh on each run at 5 fps and sampled once a second; the model's readings are simulated from what was drawn plus the slips named in the table.

| Clip | Scenario | Expected | Got | Incidents | |
|---|---|---|---|---|---|
| S01 | four people in full PPE, forklift working the lane | CLEAR | CLEAR | none | ✅ |
| S02 | walks along the lane edge, feet just outside it | CLEAR | CLEAR | none | ✅ |
| S03 | stands in the lane while the forklift is parked outside it | CLEAR | CLEAR | none | ✅ |
| S04 | crosses the lane in about a second | INCIDENT | INCIDENT | PEDESTRIAN_IN_FORKLIFT_LANE 7-7s | ✅ |
| S05 | darts across between two sampled frames | INCIDENT | CLEAR | none | ❌ |
| S06 | no vest for 1.5 s (under the 2 s rule) | CLEAR | CLEAR | none | ✅ |
| S07 | no vest for 4 s | COACHING | COACHING | NO_HIVIS 5-9s | ✅ |
| S08 | two people cross paths, one without a vest the whole clip | COACHING | COACHING | NO_HIVIS 0-9s; NO_HIVIS 11-19s | ✅ |
| S09 | footage at half brightness, everyone in PPE | CLEAR | CLEAR | none | ✅ |
| S10 | half brightness; model says 'no vest' for 3 s on someone wearing one | CLEAR | CLEAR | none | ✅ |
| S11 | no hard hat in racking for 3 s | COACHING | COACHING | NO_HARD_HAT 6-9s | ✅ |
| S12 | model's hard-hat call flickers on alternate frames | CLEAR | CLEAR | none | ✅ |
| S13 | five people, one near miss, one without a hat | INCIDENT | INCIDENT | PEDESTRIAN_IN_FORKLIFT_LANE 9-11s; NO_HARD_HAT 0-19s | ✅ |
| S14 | model misses the forklift on one frame of the near miss | INCIDENT | INCIDENT | PEDESTRIAN_IN_FORKLIFT_LANE 8-10s | ✅ |
| S15 | standing in the lane when a forklift arrives at 10 s | INCIDENT | INCIDENT | PEDESTRIAN_IN_FORKLIFT_LANE 11-19s | ✅ |

## Known misses

- S05 (darts across between two sampled frames): got CLEAR (none), expected INCIDENT
