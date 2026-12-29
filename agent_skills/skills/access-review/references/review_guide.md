# Running an access review

## Order of work

1. **Leavers first.** Remove all access for people who have left today, not
   at the next review. If an account was used after the leaving date, treat it
   as a possible security incident. Keep the logs and tell security before
   removing access, so the evidence is not lost.
2. **Orphan accounts.** An account with no person behind it is either a
   leaver the HR export missed, a contractor outside HR, or a shared account.
   Disable it until someone claims it.
3. **Segregation of duties.** A conflict needs one of three outcomes:
   - remove one of the two roles;
   - a documented compensating control, such as a second approver in the
     system or a monthly review of that person's transactions;
   - a time-limited exception, approved by the risk owner.
4. **Self-approved and unapproved privileged access.** Have the right
   approver confirm it now, or remove it.
5. **Dormant access.** Remove it. It is easy to grant again if needed.
6. **Manager certification.** Send each manager the packet for their team.
   Lines marked keep need a confirmation; lines marked decide need a reason
   either way.

## Rules

- A reviewer never certifies their own access. Their manager or the security
  team does.
- "Keep, they might need it" is not a reason. Access follows the current job.
- Record each decision with the reviewer, date and reason. That record is the
  audit evidence.
- Service accounts need a named owner, the reason for their access, and a key
  rotation date.
