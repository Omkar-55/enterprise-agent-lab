# Audit readiness: evidence and live access in one fix list

**The job:** SOC 2 fieldwork starts in a few weeks. The security team checks
that the evidence exists, and IT checks who has access. An auditor tests
both, and also tests a third thing: whether the list of leavers that the
deprovisioning test runs on is complete. This workflow does all three on the
same company's data and gives one list of fixes with owners and dates.

| Step | Skill |
|---|---|
| Leavers from HR compared with IT's offboarding log | (this workflow) |
| Evidence gaps and deprovisioning against the HR leavers | [soc2-evidence-check](../../skills/soc2-evidence-check) |
| Leavers, SoD conflicts, self-approval and orphans in today's access | [access-review](../../skills/access-review) |
| One fix list mapped to controls, with owners and fix-by dates | (this workflow) |

When the evidence check and the access review report the same leaver on the
same system, the fix list shows it once and says both sources agree.

```bash
python3 run_audit_readiness.py --start 2026-07-01 --end 2026-12-31 --as-of 2027-01-15 --fieldwork 2027-02-01 --format md
```

## What comes out (synthetic company in `data/`)

```text
# Audit readiness: 17 days to fieldwork (2027-02-01)

Evidence: 73.7% of control periods clean. Fix list: 16 high, 2 medium, 2 low. 1 of 4 leavers missing from the offboarding log.

| high | population | Neha Joshi left on 2026-11-20 but is not in the offboarding log, so the deprovisioning test would not cover them |
| high | CC6.2 | TERMINATED_ACTIVE li.wei aws:admin: Li Wei left on 2026-12-11; last login 2026-12-20, after leaving: treat as a possible security incident; the removal log also has no removal for it |
| high | CC6.3 | SOD_CONFLICT asha.menon erp:vendor_create + bank:release_payment: ... a person can create a vendor and pay it |
| high | CC6.1-MFA | no evidence for this period (2026-09): MFA enforcement report, due 2026-10-15 |
| high | CC7.2-VULN | approver is the control owner (segregation of duties) (2026-09): Sara Lim approved own evidence |
```

(Five of the 20 lines, with the fix, owner and date columns trimmed.)

The population line matters most. Neha left in November but never reached
IT's offboarding log. A deprovisioning test run on that log would pass, while
she still held ERP and bank access and logged in two weeks after leaving.
Only the HR roster shows it.

## Data

- `hr.csv`: the HR roster, which has the full list of leavers.
- `offboarding_log.csv`: IT's list of leavers, with one missing.
- `removals.csv`: when each leaver's access was removed, per system.
- `entitlements.csv`: who holds which role today.
- `evidence.csv` and `controls.json`: the evidence index and control set from
  soc2-evidence-check.
- `access_policy.json`: privileged roles and conflict pairs from access-review.

## Limits

- Control mappings (CC6.1, CC6.2, CC6.3) are a common reading of the SOC 2
  criteria. Use your own control matrix.
- Fix-by dates spread the time left before fieldwork by severity. Adjust them
  to the team's capacity.
- This prepares the fixes. It does not certify anything, and nothing in it
  should be backdated.
- All data is synthetic.
