# Collections playbook

## Priority

Priority score = sum over overdue invoices of (open amount x days overdue),
times the customer's risk weight. Big and old debts from risky customers come
first; a small invoice a few days late does not crowd out a large one.

## Before contacting

- **Disputed invoices** go to the dispute queue: fix the dispute (credit
  note, proof of delivery) before asking for money.
- **Promise to pay in the future:** wait until the date has passed.
- **Contacted in the last few days:** hold off; repeated contact damages the
  relationship and rarely speeds payment.

## Escalation ladder (default policy)

| Oldest overdue | Action |
|---|---|
| 1-30 days | Reminder email with invoice copies |
| 31-60 | Call the accounts payable contact |
| 61-90 | Escalate to the customer's finance head; consider holding new orders |
| 90+ | Final notice and credit hold; legal review before any notice |

A broken promise to pay moves the customer up one step.

## Messages

Factual and courteous: invoice numbers, amounts, due dates, what was promised,
and a clear ask (a payment date). Never threaten action the policy does not
allow, and never discuss the debt with anyone other than the customer's
authorised contacts.
