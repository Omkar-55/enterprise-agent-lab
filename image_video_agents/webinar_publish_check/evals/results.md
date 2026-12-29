# Webinar publish check scenario eval

**dev: 3/9 (33%)**  
**held-out: 1/8 (12%)**  

Pass means nothing that must be cut is left in (at least 90% of each marked slide or pop-up is cut), nothing else is cut beyond the pop-up padding, the slide count and chapters are right, and the verdict matches where the case sets one. The held-out set was written and committed with the dev set before any tuning and is never used to tune.

## dev

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| D01 | clean webinar, nothing to cut | READY; no cuts | - | ✅ |
| D02 | marked slide shown twice | PUBLISH_AFTER_EDIT; 10-15s, 20-24s | - | ✅ |
| D03 | bullets build one by one on two slides | READY; no cuts | 2 slides, expected 4 | ❌ |
| D04 | pop-up during a section slide | PUBLISH_AFTER_EDIT; 4.6-8.4s | 2 slides, expected 4; chapters ["What's new"] | ❌ |
| D05 | the word confidential in an ordinary title | READY; no cuts | 2 slides, expected 3 | ❌ |
| D06 | presenter flicks past a marked slide in 1.2 s | PUBLISH_AFTER_EDIT; 12-13.2s | 4 slides, expected 5 | ❌ |
| D07 | two pop-ups back to back | PUBLISH_AFTER_EDIT; 5.6-8.4s | leaked notification 8.4-10.5s (0.0s cut); 2 slides, expected 3 | ❌ |
| D08 | most of the recording is marked | HOLD; 3-20s | 3 slides, expected 4 | ❌ |
| D09 | model misses the band's text | REVIEW_CUTS; 10-16s | - | ✅ |

## held-out

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| H01 | marking only in the footer, no band | READY; no cuts | leaked marked slide 10-17s (0.0s cut); 2 slides, expected 4 | ❌ |
| H02 | amber DRAFT band instead of red | HOLD; 4-11s | 3 slides, expected 4 | ❌ |
| H03 | pop-up across a slide change | PUBLISH_AFTER_EDIT; 8.2-12s | 2 slides, expected 4 | ❌ |
| H04 | a marked section divider | HOLD; 14-24s | 6 slides, expected 7; chapters ["What's new", 'Q&A'] | ❌ |
| H05 | a big red bar chart (not a marking) | READY; no cuts | - | ✅ |
| H06 | marked slide on screen for 0.8 s | PUBLISH_AFTER_EDIT; 10-10.8s | 4 slides, expected 5 | ❌ |
| H07 | same slide three times between others | READY; no cuts | 2 slides, expected 5 | ❌ |
| H08 | model misses a footer-only marking | READY; no cuts | leaked marked slide 4-11s (0.0s cut); 2 slides, expected 3 | ❌ |
