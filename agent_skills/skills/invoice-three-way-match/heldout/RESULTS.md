# Held-out messy inputs: invoice-three-way-match

**5 of 8 passed.** Eight vendor invoice exports written the way real ones arrive, against one purchase order for cables and lugs.

The expected results were written before the script was run on these files, and the script was not
changed afterwards to pass them. Regenerate with `python3 harness/heldout_eval.py --skill invoice-three-way-match --write`.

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

## What the failures mean

Two expectations were corrected after the first run, because the cases were wrong, not the script: excel_floats and price_rounding expected approve for invoices of 578,200, which is above the 500,000 auto-approve limit, so hold is the right decision. Those two cases now check only what they were written to test (the PO line is found; the rounded price is not flagged). No script was changed.

The failures left are real gaps. Amounts with a rupee sign stop the run with a one-line error instead of being read. An Excel line number written as 1.0 does not match PO line 1, so the invoice is held as having no PO. A Total row at the bottom of the export stops the run instead of being skipped. Each fails safe (an error or a hold, never an approval), and each is the next fix to make, tested against new held-out files rather than these.
