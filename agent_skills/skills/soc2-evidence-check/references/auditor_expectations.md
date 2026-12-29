# What an auditor looks for in evidence

For a SOC 2 Type II, the auditor tests that each control operated through
the whole observation window. The usual reasons evidence fails:

- **Gaps.** A monthly control with eleven reports in twelve months counts
  as an exception for the missing month. A late report is a weaker exception.
- **Evidence from the wrong time.** A report produced before the period
  started cannot show the control ran in that period.
- **No review.** Controls that need a review need a named reviewer and a
  sign-off. A blank approver field reads as "not reviewed".
- **Self-review.** The person who ran the control cannot be the one who
  approves it (segregation of duties).
- **Leavers keeping access.** Terminated users must lose access within the
  stated time on every in-scope system. One leaver with live cloud access is a
  common finding.

## Fixing findings before fieldwork

| Finding | Usual fix |
|---|---|
| Missing period | Produce it now if the system keeps history (scan logs, MFA reports). If not, record an exception with the reason and the compensating control. |
| No or self approval | Have an independent reviewer sign off now, dated today. Do not backdate. |
| Late collection | Usually acceptable with a note. Make sure the content covers the period. |
| Access not removed | Remove it today. Check the access logs for use after the leaving date, and record what you found. |

Never backdate evidence or approvals. Never edit a system report. Record
exceptions honestly: auditors handle a disclosed exception far better than one
they find themselves.
