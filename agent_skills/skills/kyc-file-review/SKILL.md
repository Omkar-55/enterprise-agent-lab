---
name: kyc-file-review
description: Reviews customer KYC files for a bank or fintech against the document requirements for each segment (individual, sole proprietor, private company) - missing document categories, expired or soon-expiring documents, unverified documents, name and date-of-birth mismatches across documents, periodic KYC update due or overdue by risk rating, and beneficial owners above the threshold without their own KYC - and marks each file complete, action needed or blocked with the documents to request. Use when a user shares KYC or onboarding file data and asks for a KYC review, re-KYC list, document checklist, periodic update status or what is missing before an account can be opened or kept active. For supplier registration checks use vendor-onboarding-checks.
license: MIT
compatibility: Needs Python 3.9+ (standard library only). Requirements are configurable and are not a statement of regulation.
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: banking-compliance
---

# KYC file review

KYC teams spend their time chasing the same gaps: an expired licence, a PAN
name spelled differently, an owner nobody collected documents for, a high-risk
file past its update date. This skill finds them across a batch of files and
writes the request list.

## Inputs

A JSON list of customer files: customer_id, segment, risk (low, medium,
high), name, last_kyc_date, documents (type, name, dob, issue or expiry date,
verified), and for companies beneficial_owners (name, stake_pct,
kyc_on_file). Use document types and attributes only, never full ID numbers.

## Steps

1. Check `assets/requirements.json` matches the institution's KYC policy;
   ask the user if unsure, and edit it rather than reasoning from memory.
2. Run:
   ```bash
   python3 scripts/kyc_review.py customer_files.json --as-of 2026-12-29 --format md
   ```
3. Read [references/kyc_notes.md](references/kyc_notes.md) and write:
   - blocked files first, each with the documents to request;
   - mismatches that need a KYC officer's judgement (close spelling variants
     vs. possible identity issues);
   - files due for periodic update in the next 90 days;
   - a customer-facing request per file, in plain words, listing only what
     is needed, if the user asks for one.

## Rules

- This is a review aid. Account restrictions and approvals are the KYC
  officer's decision.
- Never ask customers for documents beyond the policy's list.
- Do not copy ID numbers or full addresses into the report.

## Example

`examples/customer_files.json` holds six synthetic files. As of 29 Dec 2026:
1 complete, 1 action needed, 4 blocked.

- **CU-202** (high risk): dates of birth differ between passport and PAN, the
  name is spelled two ways, the 2-year update was due in May 2026, and the
  passport expires in January.
- **CU-203:** the driving licence expired in November and there is no
  photograph.
- **CU-204:** the sole proprietor has only one business proof document.
- **CU-205:** a 30% owner has no KYC on file, and the listed owners add up to
  93%.
- **CU-206** (action needed): the passport expires on 10 Feb 2027.
