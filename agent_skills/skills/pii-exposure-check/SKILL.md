---
name: pii-exposure-check
description: Checks a CSV or text file for personal data before it is shared with an AI model, a vendor or a wider internal team - emails, Indian mobile numbers, PAN, Aadhaar (with its Verhoeff check digit), payment card numbers (with the Luhn check), bank account numbers next to an IFSC, and dates of birth - with a confidence for each finding (an id column that only looks like a card number is reported as possible, not certain), a verdict per destination (share, redact first, do not share) from a sharing policy, and a masked copy when masking is enough. Use when a user wants to paste or upload a customer export, support tickets, chat logs or a spreadsheet into an AI tool, send it to a vendor or agency, or asks whether a file has personal data in it or how to anonymise it. Values are never shown in full. For checking who has access to systems, use access-review. For checking a new vendor's PAN, GSTIN and bank details, use vendor-onboarding-checks.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: data-privacy
---

# Personal data exposure check

Teams paste exports into AI tools and send them to agencies every day. Most
are fine; some carry an Aadhaar number in a free-text note or a card number in
a complaint. This skill finds those before the file leaves, says how sure it
is, and gives a verdict for the place the file is going.

## Inputs

- The file to share: a CSV (column names help the confidence) or plain text.
- `--destination llm|vendor|internal`, matched against
  `assets/sharing_policy.json`: what each destination may not receive even
  masked (block), and what it may receive once masked (redact).

## Steps

1. Run:
   ```bash
   python3 scripts/pii_scan.py export.csv --destination llm --format md
   python3 scripts/pii_scan.py export.csv --destination llm --redact-out export_masked.csv   # when the verdict is redact first
   ```
2. Read [references/what_to_do.md](references/what_to_do.md).
3. Deliver:
   - the verdict and the reason in one line;
   - the table of what was found, by kind and column, with how sure;
   - each possible finding, for a person to check;
   - what to remove or mask, and the masked copy if one was written.

## Rules

- Never repeat a full value found in the file. Use the masked samples.
- A possible finding in a blocked kind stops the share until a person checks
  it. Do not decide it is a false alarm yourself.
- The script finds patterns; it does not find names, addresses or health
  details in free text. Say so when free-text columns are present.
- Do not upload or send the file. Report only.

## Example

`examples/support_export.csv` has four synthetic support tickets. For an AI
model the verdict is **do not share**: one agent note holds an Aadhaar number
that passes its check digit, and one message holds a card number that passes
the Luhn check. It also finds three emails, two mobile numbers and a PAN, which
could go once masked. One 12-digit order id also passes the Aadhaar check
digit; it is reported as possible, because the column is an id.
`examples/clean_feedback.csv` gets **share**.
