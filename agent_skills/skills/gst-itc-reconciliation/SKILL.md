---
name: gst-itc-reconciliation
description: Reconciles GST input tax credit between the purchase register and the supplier-filed GSTR-2B - matches invoices by supplier GSTIN and invoice number in any format, sorts each into matched, value mismatch, wrong tax head (IGST against CGST and SGST), not eligible in 2B, missing from 2B, probable match with a different number, booked under an invalid GSTIN, or in 2B but not booked - and gives the ITC claimable now, the ITC that needs a supplier to act, the ITC that needs review, the ITC past its claim window, and the suppliers to chase. Use when a user shares a purchase register and GSTR-2B (or 2A) and asks how much ITC they can claim, why 2B does not match the books, which suppliers have not filed, or for a monthly GST reconciliation. For matching invoices to purchase orders and goods receipts, use invoice-three-way-match.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: indirect-tax
---

# GST ITC reconciliation

Each month, finance can claim input tax credit only for invoices that its
suppliers have reported, and only as reported. This skill finds the gap
between what the books expect and what the 2B shows, and turns it into a
list of supplier follow-ups and a number that is safe to claim.

## Inputs

- `purchase_register.csv` (books) and `gstr2b.csv` (portal download), each
  with supplier_gstin, supplier_name, invoice_no, invoice_date,
  taxable_value, igst, cgst, sgst. The 2B may also have filing_period and
  itc_available (Y/N).
- `assets/recon_policy.json`: the rupee tolerance, how many days apart a
  probable match may be, and the claim deadline after the financial year.
- Dates can be ISO or day first (`08/10/2026`, `08-Oct-2026`). Amounts may
  carry Rs., INR or a rupee sign and Indian digit grouping.

## Steps

1. Run:
   ```bash
   python3 scripts/itc_recon.py purchase_register.csv gstr2b.csv --as-of 2026-12-29 --format md
   ```
2. Read [references/reading_the_recon.md](references/reading_the_recon.md).
3. Deliver:
   - the four numbers: claimable now, needs the supplier, needs review, past
     the claim window;
   - the supplier chase list, with invoice numbers and amounts per supplier,
     and a short drafted note to each;
   - every probable match and invalid GSTIN, with what to check;
   - invoices in 2B that are not in the books, as items to find, not to claim.

## Rules

- Never count a probable match, an invalid GSTIN or an invoice marked not
  eligible as claimable. Say what to check instead.
- The claim deadline in the policy file is a setting, not legal advice. Say
  so when an invoice is past it, and point to a tax adviser.
- Draft only; do not file returns or send supplier notes.

## Example

`examples/` has eight synthetic purchase invoices from five suppliers and
seven 2B rows. As of 29 Dec 2026, ITC in the books is 1,11,050:

- **Claimable now:** 32,400 (two matched invoices, and the lower amount on
  one Orbit Logistics invoice billed at 21,600 but filed at 18,000).
- **Needs the supplier:** 25,200. Orbit has not filed one invoice, and
  Kiran Electricals charged IGST where the books have CGST and SGST.
- **Needs review:** 37,250. Vertex IT's VIT-2026-091 appears in 2B as
  VIT-2026-901, the Saffron Caterers GSTIN in the books fails its check digit
  (2B has the right one), and that invoice is marked not eligible.
- **Past the claim window:** 16,200 on a February 2026 invoice that never
  reached 2B.
