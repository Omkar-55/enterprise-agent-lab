# Packaging artwork proofing scenario eval

**dev: 6/9 (67%)**  
**held-out: 6/8 (75%)**  

Pass means the decision is right and every expected finding is raised with nothing extra. In cases where a field changed, an UNREQUESTED_CHANGE alongside is allowed. The held-out set was written and committed with the dev set before any tuning and is never used to tune.

## dev

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| D01 | only the approved changes | APPROVE: no findings | - | ✅ |
| D02 | typo in the ingredients | RETURN_TO_DESIGN: COPY_MISMATCH | - | ✅ |
| D03 | milk not in bold | RETURN_TO_DESIGN: ALLERGEN_NOT_EMPHASISED | - | ✅ |
| D04 | net quantity written 'Net 150gm' | RETURN_TO_DESIGN: COPY_MISMATCH, NET_QTY_FORMAT, UNREQUESTED_CHANGE | extra COPY_MISMATCH | ❌ |
| D05 | barcode with two digits swapped | RETURN_TO_DESIGN: BARCODE_INVALID, UNREQUESTED_CHANGE | - | ✅ |
| D06 | a valid barcode from another SKU | RETURN_TO_DESIGN: BARCODE_WRONG, UNREQUESTED_CHANGE | - | ✅ |
| D07 | fat value edited | RETURN_TO_DESIGN: NUTRITION_MISMATCH, UNREQUESTED_CHANGE | - | ✅ |
| D08 | barcode printed right, model misreads one digit | RETURN_TO_DESIGN: BARCODE_INVALID | RETURN_TO_DESIGN, expected APPROVE (BARCODE_INVALID) | ❌ |
| D09 | brand banner recoloured | APPROVE: no findings | approved in error; missed UNREQUESTED_CHANGE | ❌ |

## held-out

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| H01 | peanuts added to the ingredients, not in bold | RETURN_TO_DESIGN: ALLERGEN_NOT_EMPHASISED, COPY_MISMATCH | extra COPY_MISMATCH | ❌ |
| H02 | net quantity printed 3.4 mm tall | RETURN_TO_DESIGN: NET_QTY_TOO_SMALL, UNREQUESTED_CHANGE | - | ✅ |
| H03 | sodium row missing from the table | RETURN_TO_DESIGN: NUTRITION_MISMATCH, UNREQUESTED_CHANGE | - | ✅ |
| H04 | two ingredients swapped round | RETURN_TO_DESIGN: COPY_MISMATCH | - | ✅ |
| H05 | logo nudged 4 px | RETURN_TO_DESIGN: UNREQUESTED_CHANGE | - | ✅ |
| H06 | proof exported as a JPEG, nothing changed | APPROVE: no findings | - | ✅ |
| H07 | milk is bold, model doesn't notice | RETURN_TO_DESIGN: ALLERGEN_NOT_EMPHASISED | RETURN_TO_DESIGN, expected APPROVE (ALLERGEN_NOT_EMPHASISED) | ❌ |
| H08 | licence number one digit off | RETURN_TO_DESIGN: COPY_MISMATCH, UNREQUESTED_CHANGE | - | ✅ |
