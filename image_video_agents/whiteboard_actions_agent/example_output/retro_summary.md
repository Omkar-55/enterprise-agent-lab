# Retro 22 Dec 2026 · 5 actions, 3 ready

> ⚠️ 1 note(s) on the board were not read (marked NOT READ on the photo, in To improve). Please read them out before you close this.

![Annotated board](board_annotated.jpg)

## Actions

| # | Action | Owner | Due | Status |
|---|---|---|---|---|
| A1 | Add retry + alert on payment webhook | Priya Kumar | Thu 24 Dec | ready |
| A2 | Write on-call runbook | — | — | needs owner |
| A3 | Fix flaky checkout test | Rahul Kapoor / Ritu Krishnan? | Sat 09 Jan | ambiguous owner |
| A4 | Review vendor SLA | Anil Mehta | Thu 31 Dec | ready |
| A5 | Latency dashboard for checkout | Sana Qureshi | Fri 15 Jan | ready |

## Questions for the team

- **A2 Write on-call runbook:** Who owns this? (no owner written; merged with: 'Runbook for on-call!!')
- **A3 Fix flaky checkout test:** Which one: Rahul Kapoor or Ritu Krishnan? ('RK' fits Rahul Kapoor and Ritu Krishnan; Sat 09 Jan is a Saturday; confirm the date)

## Dates adjusted

- A1: 'Fri' is Fri 25 Dec, a holiday; moved to Thu 24 Dec
- A4: 'next week' is Fri 01 Jan, a holiday; moved to Thu 31 Dec

## Went well

- Checkout release went out with zero rollbacks
- New on-call rota is fairer
- Design review caught the refund edge case
- Pairing on the search bug

## To improve

- Payment webhook failed silently for 2 hours
- No runbook when it broke at 2am
- Flaky checkout test blocks merges
- Vendor SLA unclear
