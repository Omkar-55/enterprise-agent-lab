# Metric pitfalls and how to write them correctly

The mistakes that make two dashboards disagree, in the order they usually bite.

| Pitfall | Symptom | Fix |
|---|---|---|
| Test and internal accounts counted | Revenue jumps on QA days | Filter `is_test = 0` (or the company's flag) in every metric |
| Wrong status set | Revenue includes cancelled orders; refund rate looks too low | Write the allowed statuses explicitly; never `status != 'cancelled'` |
| UTC days for a local business | Daily numbers shift; late-evening orders land on the wrong day | Convert the timestamp before filtering (see below) |
| Counting rows, not entities | "Active users" counts orders | `COUNT(DISTINCT user_id)` |
| Integer division | Ratios come out as 0 | Multiply by `1.0` or cast to a decimal type |
| Unguarded division | Query fails on an empty period | `NULLIF(denominator, 0)` |
| Inclusive end date | A day counted in two periods | Half-open ranges: `>= start AND < end` |
| Joins that fan out | Revenue doubles after joining order items | Aggregate before joining, or join on unique keys only |

## Time-zone conversion by warehouse (UTC timestamp to IST)

| Warehouse | Expression |
|---|---|
| SQLite (used by the fixture) | `datetime(created_at, '+330 minutes')` |
| PostgreSQL | `created_at AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Kolkata'` |
| BigQuery | `DATETIME(created_at, 'Asia/Kolkata')` |
| Snowflake | `CONVERT_TIMEZONE('UTC', 'Asia/Kolkata', created_at)` |
| Databricks / Spark SQL | `from_utc_timestamp(created_at, 'Asia/Kolkata')` |

## Writing a definition that can be checked

A good definition names: the entity counted (orders, users), the filters
(status values, test accounts), the time field and zone, the period boundaries
(half-open), how ties and nulls are treated, and what an empty period returns.
