# Extraction schema

One JSON object per contract (a list for several). Use `null` when the
contract does not say; never guess a value.

| Field | Type | Notes |
|---|---|---|
| contract_id | string | Your id for the contract |
| file | string | Path of the contract text, relative to `--contracts-dir` |
| counterparty | string | The other party's legal name as written |
| contract_type | string | Short label |
| start_date, end_date | YYYY-MM-DD | Of the current term |
| auto_renew | bool | True only if renewal happens without anyone acting |
| renewal_term_months | int | Length of each renewal |
| non_renewal_notice_days | int | Notice needed to stop auto-renewal |
| termination_convenience_notice_days | int | Notice to end early without cause |
| payment_terms_days | int | Days we have to pay (or they have, if we are the supplier) |
| fee | object | `{amount, period, currency}` |
| price_changes | list | `{type: escalation/cap/revision, pct, when, quote}` |
| slas | list | `{metric, target, remedy, quote}` |
| obligations | list | `{party: us/them, what, when, quote}` |
| evidence | object | A verbatim quote for every key field you filled: end_date, auto_renew, non_renewal_notice_days, termination_convenience_notice_days, payment_terms_days |

## `when`

| Shape | Example |
|---|---|
| one date | `{"date": "2027-03-31"}` |
| monthly | `{"recurrence": "monthly", "day": 7}` |
| annual | `{"recurrence": "annual", "month": 4, "day": 30}` |
| quarterly | `{"recurrence": "quarterly", "dates": ["01-01", "04-01", "07-01", "10-01"]}` |
| triggered by an event | `{"event": "within 30 days of termination"}` (shown in the register, not the calendar) |

## Quotes

Copy quotes exactly, character for character, from the contract (whitespace
and curly quotes are ignored when checking). A quote is the shortest phrase that
proves the value: "at least sixty (60) days before the end of the then-current
term", not the whole clause. If the value comes from two places, quote the one
that sets it.

## Reading tricky clauses

- "Renews unless either party gives notice X days before expiry" means
  auto_renew true, and the notice is non-renewal notice.
- "Either party may terminate with X days' notice" is termination for
  convenience, not non-renewal.
- Fixed-term contracts with no renewal clause are auto_renew false.
- A cap on increases ("up to 8%") is not an escalation; record it as type `cap`.
