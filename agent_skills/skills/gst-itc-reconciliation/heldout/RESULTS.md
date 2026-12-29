# Held-out messy inputs: gst-itc-reconciliation

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill gst-itc-reconciliation --write`.

## Round 1: 7 of 7 pass

Seven reconciliations written the way books and portal downloads really differ, written before the script was run on them.

First run, before any fix: 7 of 7.

| Case | What is messy about it | Result |
|---|---|---|
| number_formats | Books INV/26-27/0007, 2B inv 26-27 7 for the same invoice | pass |
| portal_headers | The 2B saved with the portal's own column names (GSTIN of supplier, Integrated Tax) | pass |
| lowercase_gstin | GSTIN in the books in lower case with spaces around it | pass |
| rupee_and_credit_note | Rupee signs, grouping and a credit note in brackets in the books; minus signs and day-first dates in 2B | pass |
| paise_rounding | Tax differs by 80 paise between books and 2B | pass |
| booked_twice | The same invoice booked twice, once as OL-9002 and once as OL/9002 | pass |
| transposed_number | Books KE/181 dated 12/10/2026, 2B KE/118 dated 10 Oct, same tax | pass |

All seven passed on the first run. The same person wrote the script and these files, so this shows the script handles the slips it was designed for; it is not a blind test. The next round should come from a real portal download and a real purchase register.

## Round 2: 3 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 3 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| gstin_lower_spaced | Books GSTINs in lower case with a trailing space | pass |
| amounts_rupee | Books amounts written ₹50,000.00 | pass |
| itc_available_words | 2B ITC available written Yes and No | pass |
