# Catalog image QA scenario eval

**dev: 8/8 (100%)**  
**held-out: 6/8 (75%)**  

Pass means exactly the expected issues are raised for the image, nothing missed and nothing extra. The held-out set was written and committed with the dev set before any tuning and is never used to tune.

## dev

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| D01 | clean red mug | no issues (fill 0.78, pixels say red, sharp 0.164) | - | ✅ |
| D02 | light grey studio background | BACKGROUND_NOT_WHITE (fill 0.78, pixels say red, sharp 0.167) | - | ✅ |
| D03 | product fills half the frame | PRODUCT_TOO_SMALL (fill 0.46, pixels say red, sharp 0.158) | - | ✅ |
| D04 | 900 px image | LOW_RESOLUTION (fill 0.78, pixels say red, sharp 0.163) | - | ✅ |
| D05 | 4:3 image | NOT_SQUARE (fill 0.84, pixels say black, sharp 0.151) | - | ✅ |
| D06 | out of focus | BLURRY (fill 0.79, pixels say red, sharp 0.046) | - | ✅ |
| D07 | sheet says red, mug is green | COLOR_MISMATCH (fill 0.78, pixels say green, sharp 0.165) | - | ✅ |
| D08 | navy tee listed as blue | no issues (fill 0.73, pixels say navy, sharp 0.167) | - | ✅ |

## held-out

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| H01 | white sneaker on white | no issues (fill 0.91, pixels say brown, sharp 0.225) | - | ✅ |
| H02 | off-white background (245) | no issues (fill 0.78, pixels say red, sharp 0.166) | - | ✅ |
| H03 | soft shadow under the product | no issues (fill 0.86, pixels say navy, sharp 0.162) | - | ✅ |
| H04 | black bottle listed as charcoal | no issues (fill 0.84, pixels say black, sharp 0.16) | - | ✅ |
| H05 | slightly soft but fine | no issues (fill 0.78, pixels say red, sharp 0.125) | - | ✅ |
| H06 | beige lamp listed as brown | PRODUCT_TOO_SMALL (fill 0.68, pixels say beige, sharp 0.159) | extra PRODUCT_TOO_SMALL | ❌ |
| H07 | 4:3 on the own site (allowed) | NOT_SQUARE (fill 0.78, pixels say red, sharp 0.158) | extra NOT_SQUARE | ❌ |
| H08 | sheet says blue, mug is red | COLOR_MISMATCH (fill 0.78, pixels say red, sharp 0.164) | - | ✅ |
