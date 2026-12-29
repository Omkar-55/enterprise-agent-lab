# Release 2.14.0 (2026-12-23)

## Breaking changes

- In the v2 Payouts API, the response field `amount_paise` is renamed `amount_minor`.
  - **What you need to do:** read `amount_minor`. Both fields are returned until 2027-03-31.
- API endpoints no longer accept TLS 1.1 connections from 2027-01-15.
  - **What you need to do:** make sure your servers connect with TLS 1.2 or later before 2027-01-15.

## New

- Subscriptions can collect recurring payments through UPI AutoPay mandates, up to INR 15,000 per debit without extra authentication.
- You can export the disputes list from the dashboard as a CSV file.

## Improved

- Payment status lookups are faster: p95 latency is down from 420 ms to 140 ms.

## Fixed

- Failed webhooks are now retried for up to 24 hours with backoff, as documented. Before this release, retries stopped after 3 attempts.
