# Parcel label scenario eval

**28/29 parcels pass (97%)** · bad labels cleared for pickup: 0

Label photos are generated fresh on each run and checked as one batch; the model's reading is simulated from what was printed, so this measures the label rules and the pixel check.

| Parcel | Scenario | Expected | Got | First finding | |
|---|---|---|---|---|---|
| PX-00 | clean label | DISPATCH | DISPATCH |  | ✅ |
| PX-01 | wrong check digit | RELABEL | RELABEL | TRACKING_INVALID | ✅ |
| PX-02 | two tracking digits transposed | RELABEL | RELABEL | TRACKING_INVALID | ✅ |
| PX-03 | letter O printed for a zero | RELABEL | RELABEL | TRACKING_INVALID | ✅ |
| PX-04 | three-way swap (gets 5's label) | HOLD | HOLD | LABEL_SWAP | ✅ |
| PX-05 | three-way swap (gets 6's label) | HOLD | HOLD | LABEL_SWAP | ✅ |
| PX-06 | three-way swap (gets 4's label) | HOLD | HOLD | LABEL_SWAP | ✅ |
| PX-07 | name in capitals on the label | DISPATCH | DISPATCH |  | ✅ |
| PX-08 | name as initial and surname | DISPATCH | DISPATCH |  | ✅ |
| PX-09 | pincode printed with a space | DISPATCH | DISPATCH |  | ✅ |
| PX-10 | pincode one digit off | HOLD | HOLD | ADDRESS_MISMATCH | ✅ |
| PX-11 | weight 5% over (inside tolerance) | DISPATCH | DISPATCH |  | ✅ |
| PX-12 | weight 20% under | RELABEL | RELABEL | WEIGHT_MISMATCH | ✅ |
| PX-13 | small parcel, 60 g off (inside the 100 g floor) | DISPATCH | DISPATCH |  | ✅ |
| PX-14 | lithium battery, mark present | DISPATCH | DISPATCH |  | ✅ |
| PX-15 | fragile, no mark | RELABEL | RELABEL | MARK_MISSING | ✅ |
| PX-16 | lithium and fragile, only fragile mark | RELABEL | RELABEL | MARK_MISSING | ✅ |
| PX-17 | carrier doesn't serve the pincode | HOLD | HOLD | NOT_SERVICEABLE | ✅ |
| PX-18 | photo in dim light | DISPATCH | DISPATCH |  | ✅ |
| PX-19 | photo at a 12° angle | DISPATCH | DISPATCH |  | ✅ |
| PX-20 | motion blur across the whole label | RELABEL | RELABEL | PHOTO_BLURRED | ✅ |
| PX-21 | glare washes out the barcode | RELABEL | RELABEL | BARCODE_NOT_VISIBLE | ✅ |
| PX-22 | smudged patch | RELABEL | RELABEL | SMUDGED_REGION | ✅ |
| PX-23 | photo slightly soft | DISPATCH | DISPATCH |  | ✅ |
| PX-24 | tracking valid but belongs to another parcel | HOLD | HOLD | LABEL_SWAP | ✅ |
| PX-25 | no weight printed | RELABEL | RELABEL | WEIGHT_MISMATCH | ✅ |
| PX-26 | first name shortened on the label (Vik for Vikram) | DISPATCH | HOLD | ADDRESS_MISMATCH | ❌ |
| PX-27 | photo at a 35° angle | DISPATCH | DISPATCH |  | ✅ |
| PX-28 | glare on the address corner only, barcode clear | DISPATCH | DISPATCH |  | ✅ |

## Known misses

- PX-26 (first name shortened on the label (Vik for Vikram)): HOLD, expected DISPATCH
