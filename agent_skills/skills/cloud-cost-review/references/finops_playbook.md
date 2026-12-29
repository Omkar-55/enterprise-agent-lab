# FinOps playbook

## Anomalies

A day is anomalous when it is at least `anomaly_min_ratio` times the series'
recent median, at least `anomaly_min_abs` above it, and a robust z-score of
`robust_z` or more (median absolute deviation, so ordinary weekend dips and
noise do not trigger). Consecutive days form one event.

| Pattern | Usual cause | First question |
|---|---|---|
| Step up that stays (ongoing) | A release changed usage (more calls, bigger model, missing cache) | What shipped on the start date? |
| Single-day spike | Backfill, load test, one-off job | Was it planned and who ran it? |
| Step up in a sandbox | Something left running | Who owns it, can it be stopped today? |

For AI inference spend, also check tokens per request and cache hit rate; a
prompt change that doubles context doubles cost.

## Waste

| Signal | Rule here | Action |
|---|---|---|
| Idle VM | CPU < 5% for 14 days | Stop or downsize; schedule non-prod off at night |
| Unattached disk | Not attached | Snapshot if needed, then delete |
| Old snapshot | Older than 90 days | Delete unless a retention rule needs it |
| Idle load balancer | No requests in 14 days | Delete |

## Tagging

Untagged spend cannot be charged back to a team, so nobody owns it. Keep it
under 5%; enforce a team tag at resource creation.

## Budget run-rate

Projected month end = month-to-date + last 7 days' average x days left. It
includes ongoing anomalies on purpose: they are still being paid for.
