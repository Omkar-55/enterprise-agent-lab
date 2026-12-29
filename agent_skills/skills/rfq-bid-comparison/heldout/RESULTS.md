# Held-out messy inputs: rfq-bid-comparison

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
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

## Round 3: 5 of 5 pass

Round 3: written blind from SKILL.md, references, assets, examples and example outputs, by a helper that did not see the script. Pushed before the script was run on it.

First run, before any fix: 4 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| pack_rounding_moq | 250 l from 20-litre drums rounds up to 13 drums (50,700); 1,000 each per dozen rounds up to 84 dozen (6,720); a 300-litre MOQ bills 300 l (57,000) and is flagged; box of 100 gives 10 boxes. SKILL description: rounds to whole packs and minimum order quantities; freight once per supplier. | pass |
| uncomparable_and_split | A per-box quote with no pack size is UNCOMPARABLE (Rules: never convert a unit it cannot compare) and a supplier missing an item is not comparable, so the cheaper Marigold and Osprey cannot win; the split award still takes Marigold's valid W-01 and Osprey's W-02 plus each freight: 86,000 + 25,000 + 1,000 = 1,12,000 vs Nightjar 1,31,000 (as Metro in the example). | pass |
| fx_terms_late_expired | USD and EUR quotes convert at the fx file (80, 90) including freight; 90-day terms are worth 1,44,000 x 12% x 60/365 = 2,840.55 (sourcing_policy, as Shieldwell in the example); a 25-day lead misses the 20 Jan date (22 days away) so both items are late; a quote valid until 20 Dec 2026 is expired. | pass |
| unknown_currency | A GBP quote with no GBP rate in the fx file must not be converted or awarded (Rules: ask for the rates to use; never convert what it cannot compare): the INR supplier wins or the script stops, and GBP is named either way. If the script stops, the award_to check is meant to pass as absent-not-equal. | pass |
| litre_kg_bag | A per-'litre' quote against an RFQ in 'l' is the same unit (SKILL description lists litre); a 25 kg bag with pack_size converts 250 kg to 10 bags; a 20-litre can with pack_size converts 100 l to 5 cans (pack_size = RFQ units per quote unit, SKILL Inputs). Tern 26,000 beats Sparrow 27,000. | pass |

First run 4 of 5. Real miss: a quote per dozen against an RFQ in pieces was costed at 83.33 dozen instead of 84 whole dozen, so it looked 53 cheaper than it would be. Counted multiples (dozen and the like) now round up to whole units like packs do. Fixes were made from this round, so it now counts as seen.
