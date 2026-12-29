# Field inspection checker scenario eval

**dev: 7/8 (88%)**  
**held-out: 6/8 (75%)**  

Pass means the verdict is right and exactly the expected findings are raised. The held-out set was written and committed with the dev set before any tuning and is never used to tune.

## dev

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| D01 | clean job | ACCEPT: no findings | - | ✅ |
| D02 | sheet reading 0.3 kWh off (within tolerance) | ACCEPT: no findings | - | ✅ |
| D03 | photos saved without location | RETURN_TO_TECH: NO_GPS | - | ✅ |
| D04 | serial differs only by O and 0 | ACCEPT: SERIAL_LOOKALIKE | - | ✅ |
| D05 | no tamper seal fitted | RETURN_TO_TECH: NO_SEAL | - | ✅ |
| D06 | site board shows another site | AUDIT: WRONG_SITE_BOARD | - | ✅ |
| D07 | serial photo reused from the earlier job, cropped and brightened | AUDIT: SERIAL_MISMATCH | missed PHOTO_REUSED | ❌ |
| D08 | first photo 2 h 50 min before closing | ACCEPT: no findings | - | ✅ |

## held-out

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| H01 | serial photo reused from the earlier job, mirrored | AUDIT: SERIAL_MISMATCH | missed PHOTO_REUSED | ❌ |
| H02 | photos taken 200 m from the site | ACCEPT: no findings | - | ✅ |
| H03 | site photo taken 30 min after closing | ACCEPT: no findings | - | ✅ |
| H04 | a blurred and a sharp serial photo | ACCEPT: no findings | - | ✅ |
| H05 | site board written with a space | ACCEPT: no findings | - | ✅ |
| H06 | model misreads the meter display | RETURN_TO_TECH: READING_MISMATCH | RETURN_TO_TECH, expected ACCEPT; extra READING_MISMATCH | ❌ |
| H07 | serial typed in lower case with spaces on the sheet | ACCEPT: no findings | - | ✅ |
| H08 | photos with no capture time | RETURN_TO_TECH: NO_TIMESTAMP | - | ✅ |
