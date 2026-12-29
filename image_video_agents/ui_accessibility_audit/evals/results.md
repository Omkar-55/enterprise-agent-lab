# UI accessibility audit scenario eval

**dev: 9/9 (100%)**  
**held-out: 7/8 (88%)**  

Pass means exactly the expected checks fire for the element, nothing missed and nothing extra. The held-out set was written and committed with the dev set before any tuning and is never used to tune.

## dev

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| D01 | grey text at 4.6:1, normal size | no issues (measured 4.61:1) | - | ✅ |
| D02 | grey text at 4.3:1, normal size | CONTRAST_TEXT (measured 4.29:1) | - | ✅ |
| D03 | large heading at 3.2:1 | no issues (measured 3.19:1) | - | ✅ |
| D04 | input border at 2.8:1 | CONTRAST_CONTROL | - | ✅ |
| D05 | icon button 20 x 20 pt | ICON_NO_NAME, TARGET_TOO_SMALL | - | ✅ |
| D06 | button 40 x 40 pt with a label | TARGET_BELOW_PLATFORM (measured 12.05:1) | - | ✅ |
| D07 | dark mode text at 5:1 | no issues (measured 5.01:1) | - | ✅ |
| D08 | JPEG screenshot, text at 4.8:1 | no issues (measured 5.5:1) | - | ✅ |
| D09 | small 12 pt text at 4.7:1 | no issues (measured 4.67:1) | - | ✅ |

## held-out

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| H01 | text across a gradient: 4.6:1 at one end, 3.2:1 at the other | CONTRAST_TEXT (measured 3.05:1) | - | ✅ |
| H02 | text at exactly 4.5:1 | CONTRAST_TEXT (measured 4.48:1) | extra CONTRAST_TEXT | ❌ |
| H03 | white label on a blue button | no issues (measured 8.13:1) | - | ✅ |
| H04 | placeholder text at 3:1 | CONTRAST_TEXT (measured 3.0:1) | - | ✅ |
| H05 | labelled input, border at 3.2:1 | no issues | - | ✅ |
| H06 | link with a 22 pt tall tap area | TARGET_TOO_SMALL (measured 6.32:1) | - | ✅ |
| H07 | tiny 11 pt text at 4.6:1 | no issues (measured 4.61:1) | - | ✅ |
| H08 | red error text at about 5:1 | no issues (measured 5.54:1) | - | ✅ |
