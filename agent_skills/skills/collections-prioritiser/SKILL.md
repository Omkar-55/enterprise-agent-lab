---
name: collections-prioritiser
description: Builds the accounts receivable collections worklist - ages open invoices into buckets, ranks customers by overdue amount, age and risk, flags broken promises to pay and customers over their credit limit, routes disputed invoices to a separate resolution queue, holds off customers contacted in the last few days, and gives each customer the next dunning action with a drafted message. Use when a user shares an AR aging report, open invoices or receivables and asks who to chase first, what to say, which accounts to put on credit hold, or for a collections plan or DSO reduction. This is money customers owe you; vendor bills you pay go to invoice-three-way-match.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: accounts-receivable
---

# Collections prioritiser

A collections team has a fixed number of calls a day. This skill decides who
gets them, what each call or email asks for, and who should not be chased yet.

## Inputs

- `invoices.csv`: invoice_id, customer_id, invoice_date, due_date, amount,
  paid, disputed (yes/no).
- `customers.csv`: customer_id, name, credit_limit, risk (low, medium,
  high), avg_days_late_12m, promise_to_pay_date, promise_amount,
  last_contact_date.
- `assets/collections_policy.json`: buckets, the action for each bucket,
  risk weights and the do-not-contact window.
- Dates can be ISO (`2026-12-29`, with or without a time) or day first
  (`29/12/2026`, `29-Dec-2026`). Month-first dates are not guessed. Amounts in
  one currency per run: with a `currency` column holding several values, the
  script stops rather than mix them.

## Steps

1. Run:
   ```bash
   python3 scripts/ar_worklist.py invoices.csv --customers customers.csv --as-of 2026-12-29 --format md
   ```
2. Read [references/collections_playbook.md](references/collections_playbook.md).
3. Deliver:
   - the aging table and the overdue share;
   - the worklist in priority order with the next action, skipping customers
     contacted recently or with a promise date still ahead;
   - a draft message per customer to contact today, with invoice numbers,
     amounts and the ask;
   - the dispute queue, with what is needed to resolve each dispute.

## Rules

- Draft only; do not send messages or place credit holds.
- No threats beyond the policy, and no legal notices without legal review.
- Disputed amounts are not chased until resolved.

## Example

`examples/` has nine synthetic invoices for five customers. As of 29 Dec 2026,
INR 17.1 lakh is open and 85% of it is overdue.

- **First:** Sapphire Textiles, 6.2 lakh at 101 days. It is over its credit
  limit and broke a promise to pay by 30 Nov.
- **Second:** Meridian Retail. It promised 4.8 lakh by 20 Dec and did not pay.
- **Held off:** Cobalt Mining was contacted two days ago, and its 75,000
  invoice is in dispute.
- **Reminder only:** Lotus Clinics is 4 days late.
