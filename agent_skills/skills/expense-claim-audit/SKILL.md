---
name: expense-claim-audit
description: Audits employee expense claims against a travel and expense policy - daily limits by grade summed per day and category, per-attendee caps for client entertainment, receipts above a threshold, non-reimbursable items such as alcohol or fines, missing pre-approval, late submission, unexplained weekend spend, duplicates and split claims (several claims at one merchant on one day that together break a limit) - and decides approve, query or reject per claim with the amount to hold and the question to send. Use when a user shares expense reports or a claims export and asks to audit, approve, check against policy, or find duplicates or policy breaches. Not for vendor invoices (invoice-three-way-match).
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: finance-operations
---

# Expense claim audit

Expense audits are mostly arithmetic and lookups; the judgement is in how the
query is worded. The script applies the policy; you write the queries.

## Inputs

`claims.csv`: claim_id, employee_id, grade, expense_date, submitted_date,
category, amount, merchant, receipt (yes/no), description, trip_id, attendees,
preapproval_id. The policy is `assets/expense_policy.json`; replace its limits
with the company's policy before auditing.

## Steps

1. Run:
   ```bash
   python3 scripts/audit.py claims.csv --format md
   ```
2. Read [references/audit_guide.md](references/audit_guide.md).
3. Report the totals (approve, query, reject, amount held), then one query per
   employee listing each item and what to send. Keep rejected duplicates
   separate with the claim they duplicate.

## Rules

- Recommend only; approvals happen in the expense tool.
- Do not accuse anyone of fraud. Patterns go to the finance controller, not
  into the employee's query.

## Example

`examples/claims.csv` holds 12 synthetic claims (INR 71,220 in total).
Result: 3 approved, 8 queried, 1 rejected, and INR 34,920 held or rejected.

- **Rejected:** a hotel night claimed twice.
- **Split claim:** three meal claims at one café on one day (4,330 in total),
  each just under the 1,500 limit.
- **Client dinner:** 21,600 for 4 people against a 3,000-a-head cap, with
  wine, on a Saturday.
- **Flight:** no pre-approval, and submitted 44 days late.
- **Also:** a cab with no receipt, and a dinner over the daily meal limit.
