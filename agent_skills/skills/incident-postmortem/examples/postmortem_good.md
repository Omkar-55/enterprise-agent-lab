# Postmortem: payments-api, 2026-12-18

## Summary
A release reduced the payments-api database connection pool from 50 to 20. Under evening load the pool saturated and UPI checkouts timed out for 44 minutes until the release was rolled back.

## Impact
Error rate above 1% from 14:06 to 14:50 IST, peaking near 7.7%. About 1,900 checkout attempts failed; failed payments are being reconciled. The month's error budget for payments-api (43.2 minutes) is fully used.

## Timeline
See the merged timeline (IST). Release at 14:01, impact from 14:06, first customer report 14:12, alert 14:17, rollback 14:42, recovery 14:50.

## Root cause
The pool size change was meant for a staging test and was merged with the release. The release checks do not compare connection settings against production load, and the error-rate alert needs 5 minutes above 2% before paging.

## What went well
- On-call acknowledged within 4 minutes and identified saturated connections quickly.
- Rollback took 4 minutes once decided.

## What went wrong
- Customers reported the problem 5 minutes before the alert fired.
- The rollout went to 100% at once, with no canary stage for configuration changes.

## Action items
| Action | Owner | Due | Type |
|---|---|---|---|
| Add a canary stage (10% for 15 min) for payments-api config changes | Priya Nair | 2027-01-15 | prevent |
| Page at 1% error rate for 2 minutes on checkout endpoints | Arjun Das | 2027-01-08 | detect |
| Block merges that change pool sizes without a load-test note | Meera Iyer | 2027-01-22 | prevent |
