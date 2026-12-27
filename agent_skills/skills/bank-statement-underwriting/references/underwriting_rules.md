# Underwriting rules used by this skill

These are generic retail and small-business lending conventions, written down so
an agent applies them the same way every time. Thresholds live in
`assets/policy.json`; a lender swaps in its own credit policy there.

## Terms

| Term | Meaning | How the script computes it |
|---|---|---|
| FOIR | Fixed Obligations to Income Ratio | (EMIs + rent, per `foir_includes`) / recurring monthly income |
| ABB | Average Bank Balance | mean of end-of-day balances, every calendar day in the period |
| Recurring income | Salary or steady business inflow | same counterparty in >= 3 months, month-to-month CV <= 15%, or a salary keyword |
| Fixed obligation | EMI, loan mandate, rent | same counterparty debit in >= 2 months, CV <= 10%, or an EMI/NACH/rent keyword |
| Bounce | Returned cheque, NACH or ECS mandate | narration has RETURN / RTN / BOUNCE / INSUFF / UNPAID (charges counted separately) |
| Max new EMI | Headroom under the FOIR cap | `max_foir_with_proposed` x income - current obligations |

## What is deliberately excluded

- **Cash deposits** do not count as income. Many lenders accept only banked,
  traceable income; cash share is reported as a flag instead.
- **SIPs and other investments** are not obligations. They can be paused.
- **Self transfers and sweeps** are ignored for income and obligations.
- **Bounce charges** are counted, not treated as obligations.

## Flags and what the analyst should do

| Code | Severity | Ask for |
|---|---|---|
| SHORT_HISTORY | high | 6 months of statements |
| NO_RECURRING_INCOME | high | ITR, salary slips or GST returns |
| HIGH_FOIR | high | Proof that a loan was closed, or a lower amount |
| HIGH_FOIR_WITH_PROPOSED | high | Offer the max new EMI instead, or a longer tenure |
| LOW_BALANCE_COVER | medium | Explanation of balance pattern |
| BOUNCES | medium / high | Reason for each return; check the credit bureau report |
| HIGH_CASH_DEPOSITS | medium | Source of cash (business type, GST turnover) |
| LARGE_UNEXPLAINED_CREDITS | medium | Source document (sale deed, loan, gift letter) |
| NEGATIVE_BALANCE | medium | Overdraft sanction letter |

## Recommendation logic

- any high flag -> `refer_to_credit_officer`
- only medium flags -> `approve_with_conditions`
- no flags -> `within_policy`

The script never says "approve" or "reject". A person makes the credit decision.
