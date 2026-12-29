# Shelf audit scenario eval

**dev: 8/8 (100%)**  
**held-out: 5/8 (62%)**  

Pass means the findings match exactly: every expected finding, nothing extra. The held-out set was written and committed with the dev set before any tuning and is never used to tune.

## dev

| Case | Scenario | Findings | Problems | |
|---|---|---|---|---|
| D01 | on plan | no findings | - | ✅ |
| D02 | a juice sold out | OUT_OF_STOCK HB-COC-1L | - | ✅ |
| D03 | photo far too dark | PHOTO_UNUSABLE - | - | ✅ |
| D04 | model misses a gap and counts full facings | RECOUNT HB-COC-1L | - | ✅ |
| D05 | two tags show the wrong price | PRICE_MISMATCH HB-FLK-475, PRICE_MISMATCH SF-OAT-500 | - | ✅ |
| D06 | competitor oats in an oats facing | FOREIGN_PRODUCT ValueMart, LOW_FACINGS SF-OAT-500 | - | ✅ |
| D07 | oats box put on the wrong shelf | EXTRA_FACINGS SF-OAT-500, LOW_FACINGS SF-OAT-500 | - | ✅ |
| D08 | soft focus, heavy JPEG | no findings | - | ✅ |

## held-out

| Case | Scenario | Findings | Problems | |
|---|---|---|---|---|
| H01 | two neighbouring juices sold out | OUT_OF_STOCK SF-JUA-1L, OUT_OF_STOCK SF-JUI-1L | - | ✅ |
| H02 | half the coconut water gone | LOW_FACINGS HB-COC-1L | - | ✅ |
| H03 | dim but readable photo | no findings | - | ✅ |
| H04 | muesli pushed left, gap at the shelf end | LOW_FACINGS SF-MUE-750 | - | ✅ |
| H05 | tag right, model misreads one price | PRICE_MISMATCH SF-PB-340 | extra PRICE_MISMATCH SF-PB-340 | ❌ |
| H06 | price tag missing under a product | no findings | missed TAG_MISSING HB-COC-1L | ❌ |
| H07 | an extra jam where honey should be | EXTRA_FACINGS SF-JAM-500, LOW_FACINGS HB-HON-500 | - | ✅ |
| H08 | too dark and the model says it's fine | no findings | missed PHOTO_UNUSABLE - | ❌ |
