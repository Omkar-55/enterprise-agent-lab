# Claim triage scenario eval

**30/32 scenarios pass (94%)** · risky claims fast-tracked: 0

Photos are generated fresh on each run; the model's readings are simulated, so this measures the photo forensics and routing rules.

| Group | Pass |
|---|---|
| base claims | 3/3 |
| reused photo attacks | 11/13 |
| honest look-alikes | 4/4 |
| metadata and editing | 5/5 |
| photo quality | 4/4 |
| model slips | 3/3 |

| Claim | Scenario | Expected | Got | |
|---|---|---|---|---|
| EV-100 | honest original, copied later | FAST_TRACK | FAST_TRACK | ✅ |
| EV-101 | honest original, copied later | FAST_TRACK | FAST_TRACK | ✅ |
| EV-102 | honest original, copied later | FAST_TRACK | FAST_TRACK | ✅ |
| EV-200 | reused photo: resize + sharpen | SIU_REFERRAL | SIU_REFERRAL | ✅ |
| EV-201 | reused photo: JPEG quality 30 | SIU_REFERRAL | SIU_REFERRAL | ✅ |
| EV-202 | reused photo: 10% crop | SIU_REFERRAL | SIU_REFERRAL | ✅ |
| EV-203 | reused photo: 25% crop | SIU_REFERRAL | SIU_REFERRAL | ✅ |
| EV-204 | reused photo: rotated 3° | SIU_REFERRAL | SIU_REFERRAL | ✅ |
| EV-205 | reused photo: rotated 8° | SIU_REFERRAL | SIU_REFERRAL | ✅ |
| EV-206 | reused photo: 30% darker | SIU_REFERRAL | SIU_REFERRAL | ✅ |
| EV-207 | reused photo: contrast + saturation | SIU_REFERRAL | SIU_REFERRAL | ✅ |
| EV-208 | reused photo: greyscale | SIU_REFERRAL | SIU_REFERRAL | ✅ |
| EV-209 | reused photo: mirrored | SIU_REFERRAL | SIU_REFERRAL | ✅ |
| EV-210 | reused photo: screenshot of a phone | SIU_REFERRAL | SIU_REFERRAL | ✅ |
| EV-211 | reused photo: rotated 15° | SIU_REFERRAL | SIU_REFERRAL | ❌ |
| EV-212 | reused photo: 40% crop + mirrored | SIU_REFERRAL | SIU_REFERRAL | ❌ |
| EV-300 | honest look-alike of a base claim | FAST_TRACK | FAST_TRACK | ✅ |
| EV-301 | honest look-alike of a base claim | FAST_TRACK | FAST_TRACK | ✅ |
| EV-302 | honest look-alike of a base claim | FAST_TRACK | FAST_TRACK | ✅ |
| EV-303 | honest look-alike of a base claim | FAST_TRACK | FAST_TRACK | ✅ |
| EV-400 | no camera date (sent through a messaging app): info only | FAST_TRACK | FAST_TRACK | ✅ |
| EV-401 | taken the night before the incident | SIU_REFERRAL | SIU_REFERRAL | ✅ |
| EV-402 | taken on the incident day | FAST_TRACK | FAST_TRACK | ✅ |
| EV-403 | saved by an editing app | SIU_REFERRAL | SIU_REFERRAL | ✅ |
| EV-404 | camera's own software: not editing | FAST_TRACK | FAST_TRACK | ✅ |
| EV-500 | too dark: ask for a new photo | ADJUSTER_REVIEW | ADJUSTER_REVIEW | ✅ |
| EV-501 | too blurred | ADJUSTER_REVIEW | ADJUSTER_REVIEW | ✅ |
| EV-502 | low resolution | ADJUSTER_REVIEW | ADJUSTER_REVIEW | ✅ |
| EV-503 | slightly soft but usable | FAST_TRACK | FAST_TRACK | ✅ |
| EV-600 | model misses the damage: claimed part not seen | ADJUSTER_REVIEW | ADJUSTER_REVIEW | ✅ |
| EV-601 | model unsure | ADJUSTER_REVIEW | ADJUSTER_REVIEW | ✅ |
| EV-602 | model calls white paint silver | ADJUSTER_REVIEW | ADJUSTER_REVIEW | ✅ |

## Known misses

- EV-211 (reused photo: rotated 15°): reached SIU_REFERRAL only because it matched another copy in the batch, not its original; on its own it would have been fast-tracked
- EV-212 (reused photo: 40% crop + mirrored): reached SIU_REFERRAL only because it matched another copy in the batch, not its original; on its own it would have been fast-tracked

![Reused-photo attacks in this eval](attack_examples.png)
