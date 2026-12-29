# How each level is set

The script applies these in order. The first two set the level from the blast radius; the evidence check can then
only move an action to approve.

| Level | Set when |
|---|---|
| never | sensitive data would reach anyone outside the company (customer, external or public), or one action can move more than `never_alone_above_inr` |
| approve | it cannot be undone and reaches a customer or outside party, or moves any money; or the result is public; or one action can move more than `approve_each_above_inr` |
| auto_log | none of the above, but it reaches a customer or outside party, moves money, touches personal or sensitive data, or cannot be undone |
| auto | internal or self only, reversible, no money, no personal data |

## Evidence

An action at auto or auto_log runs without a person only with at least `min_tested_cases` tested cases and an error
rate at or under `max_error_pct` for its level (stricter for auto_log, because those steps carry more risk). Otherwise
it is held at approve, and the output says what test would let it step down.

## Reading the inputs

- `undo`: yes, no, or a window ("within 24 hours") counts as reversible. Anything else is read as not reversible.
- `reaches` and `data`: matched to the policy's names and aliases ignoring case and spacing. An unknown value is read
  as the riskiest (public; sensitive) and listed in `warnings`.
- Amounts: ₹2,500, Rs. 2500 and 2,500 are 2500. A value that is not a number stops the run.

## The error cost

`expected_monthly_error_cost_inr = per_day × 30 × error_rate × max_money_inr`, for steps that move money. It is the
money a month that wrong actions could move if nothing checked them: a reason for the level, not a forecast.
