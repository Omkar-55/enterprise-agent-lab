---
name: vendor-onboarding-checks
description: Runs the checks procurement and finance teams do before creating a new Indian vendor - PAN and GSTIN structure and check digit, PAN embedded in the GSTIN, PAN holder type vs declared constitution, GST state vs address, IFSC and account format, account holder name vs legal name, Udyam (MSME) number and the 45-day payment rule, duplicates against the vendor master (same PAN, GSTIN or bank account, or a similar name) and screening against an internal watchlist - and returns ready, needs review or reject per vendor with the reasons. Use when a user shares vendor registration forms or a list of new suppliers and asks to validate, verify, onboard or de-duplicate them, or to check GSTIN, PAN or bank details. For a bank's customer KYC files use kyc-file-review.
license: MIT
compatibility: Needs Python 3.9+ (standard library only). Offline format checks only.
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: procurement
---

# Vendor onboarding checks

Most vendor fraud and payment errors start at onboarding: a typo in a GSTIN,
a company paid into a personal account, the same supplier created twice. These
checks run in seconds and catch most of it before the first PO.

## Inputs

- `requests.csv`: request_id, legal_name, constitution (company, firm,
  individual ...), pan, gstin, gst_registered, state, ifsc, bank_account,
  bank_account_name, udyam, payment_terms_days, directors (separated by `;`).
- `vendor_master.csv`: vendor_id, legal_name, pan, gstin, bank_account.
- `watchlist.csv` (optional): name, reason. The company's own list.

If the user has forms or PDFs, extract these fields first and show anything
you could not read.

## Steps

1. Run:
   ```bash
   python3 scripts/check_vendors.py requests.csv --master vendor_master.csv \
     --watchlist watchlist.csv --format md
   ```
2. Read [references/identifier_rules.md](references/identifier_rules.md) for
   what each finding means and what the checks cannot prove.
3. Report per vendor: status, the reason in plain words, and the exact
   document or correction to ask for (corrected GSTIN, cancelled cheque in the
   company's name, state GSTIN, Udyam certificate).
4. List the verifications still needed outside this skill: GST portal status
   and a bank penny drop for every vendor marked ready.

## Rules

- A watchlist hit is a possible match, not a finding of wrongdoing. Route it to
  compliance; do not tell the vendor why they are on hold.
- Never change bank details because a vendor asked by email; that is the most
  common payment fraud.
- Vendor data includes personal data (directors, individuals' PANs). Use it
  only for this check and do not copy it elsewhere.

## Example

`examples/` has six synthetic requests. Result: 1 ready, 3 needs review, 2 reject.

- **Reject:** a company asking to be paid into an individual's account that
  another vendor already uses; a GSTIN whose embedded PAN differs from the PAN
  given.
- **Needs review:**
  - a Maharashtra GSTIN for a Gujarat address, plus an MSME on 60-day terms;
  - a GSTIN with a typo (fails the check digit), and a name close to an
    existing vendor;
  - a director close to a watchlist name.
