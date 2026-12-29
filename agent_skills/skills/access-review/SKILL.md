---
name: access-review
description: Runs a user access review (entitlement certification) from an entitlements export, the HR roster and an access policy - finds leavers who still hold access (and logins after they left), orphan accounts with no HR record, segregation of duties conflicts such as create vendor plus release payment, self-approved access, privileged roles with no approver, dormant access and privileged access held while on leave - and builds one review packet per manager with keep, revoke or decide for every line. Use when a user shares user access lists, role or entitlement exports from ERP, cloud, code or HR systems and asks for an access review, user access certification, SoD conflict check, leaver access check or who should lose access. For checking that control evidence was collected for an audit, use soc2-evidence-check. For personal data inside a file about to be shared, use pii-exposure-check.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: identity-access
---

# Access review

Quarterly access reviews tend to become a spreadsheet that every manager
approves without reading. This skill puts the real problems first and gives
each manager a short packet with a recommendation on every line.

## Inputs

- `entitlements.csv`: user_id, system, role, granted_date, last_login,
  approved_by. Use one line per role. Join exports from several systems
  into this one file.
- `hr.csv`: user_id, name, status (active, leave or terminated),
  termination_date, department, manager_id.
- A policy file such as `assets/access_policy.json`: privileged roles, SoD
  conflict pairs, the dormant-days limit and service account prefixes. Use the
  user's own role catalogue and conflict matrix; the bundled pairs are an
  illustration.

## Steps

1. Run:
   ```bash
   python3 scripts/access_review.py entitlements.csv --hr hr.csv --as-of 2026-12-29 --format md
   ```
2. Read [references/review_guide.md](references/review_guide.md).
3. Deliver:
   - leavers and orphan accounts to remove today, and any login after the
     leaving date as a security matter;
   - SoD conflicts, each with its three possible outcomes;
   - the review packet for each manager.

## Rules

- Recommend only. Removing access is done in each system by its owner.
- Never mark a line keep only because it is low risk. Keep means the job
  needs the access.
- Do not put people's personal details beyond name and role in the packets.

## Example

`examples/` holds 15 entitlements for 9 accounts and an HR roster, all
synthetic.

- **Leaver:** Neha left on 20 Nov, still holds two roles, and logged in to the
  bank system on 5 Dec.
- **SoD conflict:** Asha can create vendors and release payments.
- **Self-approval:** Rohit posts and approves journals, and approved his own
  access.
- **Orphan account:** an ERP admin account has no person behind it.
- **Packets:** four review packets, one for each manager plus one for the
  security team.
