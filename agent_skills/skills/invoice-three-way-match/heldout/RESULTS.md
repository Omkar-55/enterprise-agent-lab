# Held-out messy inputs: invoice-three-way-match

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill invoice-three-way-match --write`.

## Round 1: 5 of 8 pass

Eight vendor invoice exports written the way real ones arrive, against one purchase order for cables and lugs.

First run, before any fix: 5 of 8 (after the expectation corrections below).

| Case | What is messy about it | Result |
|---|---|---|
| rupee_symbols | Rupee signs and Indian digit grouping in amounts, quoted cells, tax as 18% | fail: `$exit eq 0` got `2`; `invoices[invoice_id=LC/1042].decision eq "approve"` got `null` |
| excel_floats | Excel wrote line numbers and quantities as 1.0 and 200.0; ids padded with spaces | fail: `invoices[0].issues not_contains "NO_PO"` got `[{"code": "NO_PO", "detail": "PO line PO-7001/1.0 not found"}]` |
| rekeyed_duplicate | The same invoice keyed twice with a different case, a trailing space and a day apart | pass |
| totals_row | Blank rows and a Total row at the bottom of the export | fail: `$exit eq 0` got `2`; `invoices[invoice_id=LC/1045].decision eq "approve"` got `null` |
| partial_out_of_order | Two partial invoices listed out of date order, day-first dates; the later one bills past the receipt | pass |
| price_rounding | Vendor rounds 2,449.75 to 2,450 (within tolerance); another line is 5% over the PO price | pass |
| other_erp_headers | Another ERP's column names (Invoice No, Supplier, Rate, GST %) | pass |
| credit_note | A credit note with a negative quantity against an invoice already billed | pass |

Two expectations were corrected after the first run, because the cases were wrong, not the script: excel_floats and price_rounding expected approve for invoices of 578,200, which is above the 500,000 auto-approve limit, so hold is the right decision. Those two cases now check only what they were written to test (the PO line is found; the rounded price is not flagged). No script was changed.

The failures left are real gaps. Amounts with a rupee sign stop the run with a one-line error instead of being read. An Excel line number written as 1.0 does not match PO line 1, so the invoice is held as having no PO. A Total row at the bottom of the export stops the run instead of being skipped. Each fails safe (an error or a hold, never an approval), and each is the next fix to make, tested against new held-out files rather than these.

## Round 2: 2 of 5 pass

Round 2: five new exports from a different vendor and PO, written before any fix from round 1 was made.

First run, before any fix: 2 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| rs_prefix | Amounts prefixed Rs. and INR, Indian grouping, tax as "18 %" | fail: `$exit eq 0` got `2`; `invoices[invoice_id=ST-301].decision eq "approve"` got `null` |
| leading_zero_lines | Line numbers written 001 and 01 by two systems against PO line 1 | fail: `invoices[0].decision eq "approve"` got `"hold"` |
| grand_total_and_page | A Grand Total row and a Page 1 of 1 row at the bottom | fail: `$exit eq 0` got `2`; `invoices[invoice_id=ST-303].decision eq "approve"` got `null` |
| bracket_credit | A credit note with the quantity and total in brackets (6) instead of a minus sign | pass |
| units_in_qty | Quantity written with its unit, 60 nos | pass |
