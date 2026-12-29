# Writing a data contract

A contract is the producer's promise about a dataset, written so a machine can
check it on every load. Start from `dq.py profile`, then replace observed
values with business rules.

| Field | Use |
|---|---|
| primary_key | Columns that identify a row; checked for duplicates and blanks |
| freshness | Timestamp column and the maximum age of its newest value |
| row_count | Minimum rows and the largest change vs the previous run |
| columns.<name>.type | string, integer, number, date, datetime |
| required | No blanks allowed |
| allowed | Exact values (a trailing space counts as a different value) |
| min / max | Business limits, not the sample's min and max |
| pattern | Full-match regular expression |
| references | Another file and column the value must exist in |
| severity | blocking (default) or warning |

## Choosing severity

- **Blocking:** anything that makes a number on a dashboard or a payment wrong:
  duplicate keys, broken references, impossible amounts or rates, stale data.
- **Warning:** format problems that downstream code tolerates, new values that
  need a mapping.

## When a check fails

1. Do not "fix" the data in place. Quarantine the bad rows or block the load.
2. Tell the producer the check, the count and example rows.
3. If the contract was wrong (a new valid status), change the contract with
   the producer's agreement and note the date.
