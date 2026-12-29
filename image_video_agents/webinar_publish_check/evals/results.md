# Webinar publish check scenario eval

**dev: 9/9 (100%)**  
**held-out: 6/8 (75%)**  

Pass means nothing that must be cut is left in (at least 90% of each marked slide or pop-up is cut), nothing else is cut beyond the pop-up padding, the slide count and chapters are right, and the verdict matches where the case sets one. The held-out set was written and committed with the dev set before any tuning and is never used to tune.

## dev

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| D01 | clean webinar, nothing to cut | READY; no cuts | - | ✅ |
| D02 | marked slide shown twice | PUBLISH_AFTER_EDIT; 10-15s, 20-24s | - | ✅ |
| D03 | bullets build one by one on two slides | READY; no cuts | - | ✅ |
| D04 | pop-up during a section slide | PUBLISH_AFTER_EDIT; 4.6-8.4s | - | ✅ |
| D05 | the word confidential in an ordinary title | READY; no cuts | - | ✅ |
| D06 | presenter flicks past a marked slide in 1.2 s | PUBLISH_AFTER_EDIT; 12-13.2s | - | ✅ |
| D07 | two pop-ups back to back | PUBLISH_AFTER_EDIT; 5.6-11s | - | ✅ |
| D08 | most of the recording is marked | HOLD; 3-20s | - | ✅ |
| D09 | model misses the band's text | REVIEW_CUTS; 10-16s | - | ✅ |

## held-out

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| H01 | marking only in the footer, no band | HOLD; 10-17s | - | ✅ |
| H02 | amber DRAFT band instead of red | HOLD; 4-11s | - | ✅ |
| H03 | pop-up across a slide change | HOLD; 8.2-10.4s, 11.2-18.4s | leaked notification 8.5-11.5s (2.2s cut); over-cut 7.2s | ❌ |
| H04 | a marked section divider | HOLD; 14-24s | - | ✅ |
| H05 | a big red bar chart (not a marking) | READY; no cuts | - | ✅ |
| H06 | marked slide on screen for 0.8 s | PUBLISH_AFTER_EDIT; 10-10.8s | - | ✅ |
| H07 | same slide three times between others | READY; no cuts | - | ✅ |
| H08 | model misses a footer-only marking | READY; no cuts | leaked marked slide 4-11s (0.0s cut) | ❌ |
