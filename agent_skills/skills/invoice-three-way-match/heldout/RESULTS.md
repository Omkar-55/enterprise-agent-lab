# Held-out messy inputs: invoice-three-way-match

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill invoice-three-way-match --write`.

## Round 1: 8 of 8 pass

Eight vendor invoice exports written the way real ones arrive, against one purchase order for cables and lugs.

First run, before any fix: 5 of 8 (after the expectation corrections below).

| Case | What is messy about it | Result |
|---|---|---|
| rupee_symbols | Rupee signs and Indian digit grouping in amounts, quoted cells, tax as 18% | pass |
| excel_floats | Excel wrote line numbers and quantities as 1.0 and 200.0; ids padded with spaces | pass |
| rekeyed_duplicate | The same invoice keyed twice with a different case, a trailing space and a day apart | pass |
| totals_row | Blank rows and a Total row at the bottom of the export | pass |
| partial_out_of_order | Two partial invoices listed out of date order, day-first dates; the later one bills past the receipt | pass |
| price_rounding | Vendor rounds 2,449.75 to 2,450 (within tolerance); another line is 5% over the PO price | pass |
| other_erp_headers | Another ERP's column names (Invoice No, Supplier, Rate, GST %) | pass |
| credit_note | A credit note with a negative quantity against an invoice already billed | pass |

Three cases were corrected after they were first run, because the cases were wrong, not the script: excel_floats and price_rounding expected approve for invoices of 578,200, which is above the 500,000 auto-approve limit, so hold is the right decision. Those two cases now check only what they were written to test (the PO line is found; the rounded price is not flagged). No script was changed. Later, once the script read rupee signs, rupee_symbols showed a third mistake in the case: its header total was typed as 6,26,040 where the lines add to 6,23,040, and it too is above the auto-approve limit. The total was fixed and the case now checks that the amounts are read and agree.

Round 1 has since been used to make fixes (reading currency marks, Excel line numbers like 1.0, and skipping Total rows), so it now counts as seen. Round 2 is the honest number.

## Round 2: 5 of 5 pass

Round 2: five new exports from a different vendor and PO, written before any fix from round 1 was made.

First run, before any fix: 2 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| rs_prefix | Amounts prefixed Rs. and INR, Indian grouping, tax as "18 %" | pass |
| leading_zero_lines | Line numbers written 001 and 01 by two systems against PO line 1 | pass |
| grand_total_and_page | A Grand Total row and a Page 1 of 1 row at the bottom | pass |
| bracket_credit | A credit note with the quantity and total in brackets (6) instead of a minus sign | pass |
| units_in_qty | Quantity written with its unit, 60 nos | pass |
