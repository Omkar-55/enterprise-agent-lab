---
name: soc2-evidence-check
description: Audit-readiness check of SOC 2 (or ISO 27001 style) control evidence for an observation window. Matches an evidence index against the control set and flags missing monthly, quarterly or annual evidence, late collection, evidence dated before its period, missing approvers, self-approval (segregation of duties), unapproved items, and leavers whose access was removed late or never. Use when a user shares an evidence tracker, control matrix, or termination and access-removal logs and asks whether they are ready for a SOC 2 audit, what the auditor will flag, or what to fix before fieldwork. For reviewing who holds which access and SoD conflicts, use access-review.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: security-compliance
---

# SOC 2 evidence check

A Type II audit tests that each control ran through the whole window. This
skill finds the gaps an auditor would find, early enough to fix them honestly.

## Inputs

- `evidence.csv`: control_id, period (`2026-Q3`, `2026-10` or `2026`),
  collected_date, owner, approver, approved, file.
- A controls file such as `assets/controls.json`: id, title, frequency
  (monthly, quarterly or annual) and requires_approval, plus the grace days and
  deprovisioning limit. Use the user's own control matrix if they have one;
  the bundled set is an illustration.
- Optional: `terminations.csv` (employee, termination_date) and `removals.csv`
  (employee, system, removed_date).

## Steps

1. Run:
   ```bash
   python3 scripts/evidence_check.py evidence.csv --start 2026-07-01 --end 2026-12-31 \
     --as-of 2027-01-15 --terminations terminations.csv --removals removals.csv --format md
   ```
   `--as-of` is today. Periods whose grace window has not ended are reported as
   not yet due, not as gaps.
2. Read [references/auditor_expectations.md](references/auditor_expectations.md).
3. Deliver:
   - readiness: clean control periods out of those due;
   - high findings first, each with its fix and owner;
   - leavers with live access, as an action for today;
   - evidence for controls not in the matrix, as a question.

## Rules

- Never suggest backdating evidence or approvals, or editing system reports.
- A gap that cannot be filled becomes a recorded exception with a reason.
- Do not claim the organisation is compliant; this checks evidence only.

## Example

`examples/` holds a six-month window for seven controls and three leavers, all
synthetic. As of 15 Jan 2027, 14 of 20 periods are clean. The findings are:

- the September MFA report is missing;
- the September vulnerability scan was approved by its own owner;
- the December scan is not approved;
- the Q3 backup restore test has no approver, and Q4 is missing;
- one leaver still has AWS access;
- another leaver's GitHub access was removed 6 days late.
