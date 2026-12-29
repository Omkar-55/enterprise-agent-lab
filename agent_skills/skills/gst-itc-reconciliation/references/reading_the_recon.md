# Reading the reconciliation

| Status | What it usually means | What to do |
|---|---|---|
| MATCHED | Books and 2B agree within the tolerance | Claim |
| VALUE_MISMATCH | Supplier reported a different amount, often a rate or a missed line | Claim the lower amount now; ask for an amendment or a credit or debit note |
| TAX_HEAD_MISMATCH | Supplier treated the sale as inter-state (IGST) or intra-state (CGST plus SGST) differently from the books | Check the place of supply; ask for a corrected invoice |
| ITC_NOT_AVAILABLE | 2B marks the invoice as not eligible (blocked credit, time limit, or a supplier issue) | Find the reason before claiming |
| MISSING_IN_2B | The supplier has not filed it yet | Chase the supplier; claim once it appears |
| CLAIM_WINDOW_PASSED | Not in 2B and past the deadline in the policy file | Ask a tax adviser before writing it off |
| PROBABLE_MATCH | Same supplier, tax and date, different invoice number: often a typo on one side | Compare with the invoice copy; correct the books or ask the supplier to amend |
| INVALID_GSTIN | The books' GSTIN fails the format or check digit | Fix the vendor master; the 2B row the script names is usually the right GSTIN |
| NOT_IN_BOOKS | 2B has an invoice the books do not | Find it: a missed booking, a misdirected invoice, or misuse of your GSTIN |

## Cautions

- 2B is a monthly statement. An invoice missing this month may appear next
  month if the supplier files late.
- The claim deadline is set in `assets/recon_policy.json`. Rules change and
  have conditions; treat the date as a reminder, not legal advice.
- Matching ignores case, spaces, slashes and leading zeros in invoice numbers,
  so NOS/2026/0412 matches NOS-2026-412. Anything less certain is a probable
  match, never a match.
