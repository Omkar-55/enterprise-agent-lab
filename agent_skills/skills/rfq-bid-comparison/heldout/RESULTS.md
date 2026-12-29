# Held-out messy inputs: rfq-bid-comparison

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill rfq-bid-comparison --write`.

## Round 1: 8 of 8 pass

Eight small RFQs with the unit, currency, pack and date traps real bid sheets have, written before the script was run on them.

First run, before any fix: 8 of 8.

| Case | What is messy about it | Result |
|---|---|---|
| grams_vs_kg | One supplier quotes per gram, the other per kg | pass |
| per_pair | Gloves asked for each, quoted per pair with no pack size | pass |
| expired | The cheaper quote expired before the as-of date | pass |
| missing_rate | A quote in GBP with no GBP rate in the rates file | pass |
| pack_rounding | 250 bolts needed, sold in boxes of 100 | pass |
| rupee_text | Price and freight written with a rupee sign and Rs. | pass |
| all_late | The only supplier's lead time misses the required-by date | pass |
| extra_item | A supplier also quotes an item the RFQ did not ask for | pass |

All eight passed on the first run. The same person wrote the script and these files, so this shows it handles the traps it was designed for; it is not a blind test. The next round should come from real bid sheets, where units like rolls, sets and lots appear.

## Round 2: 3 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 3 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| units_currency_case | Quote units written Each and BOX, currency in lower case | pass |
| prices_grouped | Prices and freight written ₹310.00 and 6,000 | pass |
| dates_day_first | Valid-until and required-by dates written day first | pass |
