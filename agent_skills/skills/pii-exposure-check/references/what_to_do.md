# What to do with each finding

| Kind | Why it matters | Usual fix |
|---|---|---|
| Aadhaar | A national id; sharing it is restricted by law and by most policies | Remove the column or the records; do not mask and share |
| Card number | Card data rules forbid storing or sharing full numbers | Remove; keep only the last four digits if needed |
| Bank account | Used for fraud together with an IFSC | Remove, or keep the last four digits |
| PAN | Tax id; widely used for identity | Mask for AI or vendor use |
| Email, mobile | Contact data; low harm alone, more with a name | Mask, or replace with a stable token if you need to group by customer |
| Date of birth | Identifies a person together with a name | Mask, or keep only the year or an age band |

## Confidence

- **Certain:** passes its check digit or format and sits where it is expected.
- **Likely:** format fits but the check is weak (a PAN whose fourth letter is
  not P belongs to a company, not a person).
- **Possible:** passes a check but sits in a column named like an id (order,
  invoice, transaction). Check a few by hand; ids sometimes pass check digits
  by chance.

## What it does not find

Names, street addresses, health or financial details written in sentences,
landline numbers, and ids from other countries. When a file has free-text
columns, say so, and suggest a person reads a sample before sharing.
