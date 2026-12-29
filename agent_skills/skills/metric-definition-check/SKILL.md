---
name: metric-definition-check
description: Checks that a metric's SQL actually implements its written definition before it goes on a dashboard - static checks for required filters, time-zone conversion, COUNT(DISTINCT), guarded non-integer division and read-only SQL, then a behavioural test that runs the query against a fixture dataset with planted traps (test accounts, cancelled and refunded orders, late-evening UTC orders that belong to the next local day) and compares it with a reference query over several periods, naming the likely bug when the numbers differ. Use when a user shares a metric definition and SQL, asks to write or review metric SQL, or asks why two dashboards or reports disagree.
license: MIT
compatibility: Needs Python 3.9+ (standard library only, uses sqlite3).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: analytics
---

# Metric definition check

Most "the numbers don't match" meetings come from a query that does not do
what the metric's definition says. This skill tests the query against the
definition on data built to expose the usual mistakes.

## Steps

1. **Get the definition and the SQL.** Definitions live in
   `assets/metrics.json` (each with a reference query and known-wrong
   variants). To check a new metric, add an entry there first: the definition
   in words, what it requires, a reference query, and a variant for each
   mistake you expect. Read
   [references/metric_pitfalls.md](references/metric_pitfalls.md) for the list.
2. **Adapt the SQL to the fixture** if it was written for another warehouse:
   the fixture is SQLite with tables `users(user_id, is_test, signup_at)` and
   `orders(order_id, user_id, created_at, status, amount_inr)`, timestamps in
   UTC, and the period passed as `:start` and `:end` (IST, half-open). Keep the
   logic identical; change only syntax (see the time-zone table).
3. **Run the check:**
   ```bash
   python3 scripts/check_metric.py --metric completed_revenue --sql candidate.sql --format md
   ```
4. **Report** the verdict, the numbers per period, the likely bug in plain
   words with the line to change, and the corrected SQL in the user's own
   warehouse dialect. If the check passes on some periods but not others, say
   which trap that period contains.

## Rules

- A pass means the query matches the definition on the fixture, not that the
  definition is right for the business. Say so.
- Only read-only queries run; the script refuses anything else.
- Do not run user SQL against production systems from this skill.

## Example

`examples/` has four queries for the sample marketplace:

| Query | Verdict | Why |
|---|---|---|
| `revenue_good.sql` | pass | Matches on a day, a week and a month |
| `revenue_buggy.sql` | fail | December revenue 7,02,271 vs 4,77,050: includes test users and uses UTC days |
| `active_buyers_buggy.sql` | fail | Right on one day, then 189 vs 54 for the month: counts orders, not distinct users |
| `refund_rate_buggy.sql` | fail | 7.05% vs 7.80%: cancelled orders in the denominator |
