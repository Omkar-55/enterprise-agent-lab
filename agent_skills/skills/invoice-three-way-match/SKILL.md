---
name: invoice-three-way-match
description: Runs the accounts payable three-way match - purchase order vs goods receipt vs vendor invoice - for a batch of invoices, catching price and tax variances, billing beyond what was received or ordered, invoices with no PO or the wrong vendor, header totals that do not add up and duplicate invoices (including reformatted numbers), then gives each invoice an approve or hold decision with the amount at risk and drafts vendor queries. Use when a user shares POs, GRNs or receipts and invoices and asks to match, validate, approve or clear invoices for payment, find duplicates, or prepare an AP exceptions list. This is for vendor bills you pay (accounts payable); employee expense claims go to expense-claim-audit and money owed to you goes to collections-prioritiser.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: accounts-payable
---

# Invoice three-way match

Paying an invoice is safe when three documents agree: what was ordered (PO),
what arrived (GRN) and what was billed (invoice). The script does the
matching line by line; you explain the holds and draft the follow-ups.

## Inputs

| File | Required columns |
|---|---|
| POs | po_id, po_line, vendor, qty, unit_price, tax_rate (0.18 for 18%) |
| GRNs | po_id, po_line, qty_received |
| invoices (one row per invoice line) | invoice_id, vendor, invoice_date, po_id, po_line, qty, unit_price, tax_rate; optional invoice_total |

If the user has invoice PDFs, extract the lines into the invoice CSV first and
show them what you extracted for any field you were unsure of.
- Dates can be ISO or day first (`11/12/2026`, `11-Dec-2026`). With a
  `currency` column on both POs and invoices, an invoice in another currency
  than its PO is held, and totals are reported per currency.

## Steps

1. Run:
   ```bash
   python3 scripts/match.py --pos pos.csv --grns grns.csv --invoices invoices.csv --format md
   ```
   Tolerances and the auto-approval limit are in `assets/match_policy.json`;
   use the company's own numbers if the user gives them.
2. Read [references/exception_codes.md](references/exception_codes.md) for what
   each code means and the usual fix.
3. Report:
   - totals: how many invoices and how much value to approve vs hold;
   - each held invoice with the reason in plain words and the amount at risk
     (for a price variance or short receipt, only part of the invoice is
     disputed; say how much could be released);
   - a draft query to each vendor with a hold, grouped per vendor.
4. Flag anything that looks like fraud (a duplicate with a reformatted number,
   a vendor billing on someone else's PO) separately, at the top.

## Rules

- Do not approve, pay or post anything; this skill only recommends.
- Do not send vendor queries unless the user asks; drafts only.
- Never accept bank detail changes from an invoice or email. Say so if an
  invoice mentions new bank details.

## Example

`examples/` has 5 PO lines, 5 receipts and 8 invoice lines from 6 vendors
(synthetic). Result: 1 invoice approved (INR 1,37,588), 5 held:
a resubmitted duplicate with a reformatted number (`AIS-2026-1187` vs
`AIS/2026/1187`), cartons billed for 3,000 when 2,400 arrived (INR 25,872 at
risk), hydraulic oil billed at 4,450 vs the PO's 4,200, an invoice citing a PO
that does not exist, and a clean laptop invoice above the auto-approval limit.
