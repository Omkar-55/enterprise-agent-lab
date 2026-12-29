# Match exception codes

| Code | What it means | Usual cause | What AP does |
|---|---|---|---|
| NO_PO | Invoice cites a PO line that does not exist | Typo, PO not raised, maverick buying | Ask the requester for the PO; do not pay without one |
| VENDOR_MISMATCH | PO belongs to another vendor | Wrong PO number, or a fraud attempt | Call the vendor on a number from the vendor master, not the invoice |
| PRICE_VARIANCE | Unit price differs from the PO beyond tolerance | Price increase not agreed, wrong rate card | Ask buyer to confirm; pay at PO price or get a PO amendment |
| TAX_MISMATCH | Tax rate differs from the PO | Wrong HSN/SAC code, rate change | Ask vendor for a corrected invoice; input tax credit depends on it |
| NO_RECEIPT | Nothing received yet | Goods in transit, GRN not posted | Hold until the store posts the receipt |
| QTY_OVER_RECEIPT | Billed more than received (counting earlier invoices) | Short delivery, partial GRN | Pay for what was received; ask for a credit note or wait for the rest |
| QTY_OVER_PO | Billed more than ordered | Over-delivery accepted informally | Buyer approves a PO change or vendor issues a credit note |
| TOTAL_MISMATCH | Header total does not equal the lines | Arithmetic or freight not on a line | Corrected invoice |
| DUPLICATE_NUMBER | Same invoice number (ignoring punctuation and leading zeros) as one already processed | Resent invoice, or reformatted number | Reject; tell the vendor which invoice it duplicates |
| POSSIBLE_DUPLICATE | Same vendor and amount within the window | Resubmission with a new number | Check with the vendor before paying |
| ABOVE_AUTO_APPROVE_LIMIT | Clean match but over the auto-approval amount | Policy | Route to the second approver |

## Vendor queries

Keep them factual: invoice number, PO number and line, what was expected,
what was billed, what you need (credit note, corrected invoice, confirmation).
Never ask the vendor to change bank details by email, and treat any invoice that
arrives with new bank details as a fraud risk to raise with the AP lead.
