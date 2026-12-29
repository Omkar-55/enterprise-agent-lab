# Outage follow-up: from the incident to SLA credits and customer calls

**The job:** after an outage, engineering writes the postmortem, support closes
the tickets, finance works out SLA credits and account owners worry about
renewals. Each team sees one part. This workflow runs all of it from the
same outage:

| Step | Skill |
|---|---|
| Impact start, recovery and impact minutes from the metric against the SLO | [incident-postmortem](../../skills/incident-postmortem) |
| Whether the first-response SLA was met on the outage tickets | [support-ticket-triage](../../skills/support-ticket-triage) |
| Health and renewal timing per account | [customer-health-score](../../skills/customer-health-score) |
| Monthly availability per account against its commitment, the SLA credit, and one next step per account | (this workflow) |

```bash
python3 run_outage_follow_up.py --as-of 2026-12-29 --format md
```

## What comes out (synthetic data in `data/`)

```text
payments-api, 2026-12-18 14:06 to 14:50. 44 minutes of impact (58 this month in all).
SLA credits owed: 130,000. Affected ARR 17,400,000, of which 10,800,000 renews soon and is at risk.

| Account           | Health                | Availability vs commitment | Credit | Outage tickets | Next step       |
| Kestrel Travel    | amber, renews in 61d  | 99.87% vs 99.95%           | 60,000 | T-2101 missed  | credit_and_call |
| Marigold Health   | red, renews in 33d    | 99.87% vs 99.9%            | 30,000 | T-2102 met     | credit_and_call |
| Pinecrest Retail  | green, renews in 183d | 99.87% vs 99.9%            | 40,000 | T-2104 met     | credit          |
| Seabright Foods   | green, renews in 76d  | 99.87% vs 99.5%            | 0      | T-2103 met     | note            |
| Redwood Logistics | green, renews in 275d | -                          | 0      | -              | not_affected    |
```

Two accounts that renew within about two months are owed a credit, and one of
them also had its outage ticket answered late. Those are the calls an account
owner makes this week, with the credit already worked out, before the customer
raises it at renewal. The 44-minute outage on its own would not breach a 99.9%
commitment. The earlier 14-minute failover overrun this month is what tips it
over, and the workflow counts both.

## Next steps

| Step | When |
|---|---|
| `credit_and_call` | Owed a credit and renewing soon or not green: issue the credit and call this week |
| `credit` | Owed a credit: issue it before the customer asks |
| `call` | Nothing owed, but renewing soon, not green, or the outage ticket missed SLA |
| `note` | Affected, nothing owed: send the postmortem summary |
| `not_affected` | Does not use the service that went down |

## Limits

- The credit schedule in `sla_credits.json` is illustrative. Use the terms in
  each contract.
- Availability counts every minute over the SLO threshold as downtime for every
  account on the service. Partial impact is not prorated.
- All data is synthetic.
