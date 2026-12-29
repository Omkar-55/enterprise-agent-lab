# Approve a vendor invoice after 3-way match

> **Status: NEEDS REVIEW** · quality score 93/100 · generated from `invoice_approval.mp4` by `mock`

An accounts payable lead opens a pending vendor invoice, runs the PO match, records why the invoice is valid, and approves it so it joins the next payment run.

**Application:** FinOps Portal, Accounts Payable module  
**Who does this:** AP Lead, Accounts payable approver  

## Before you start
- Approver access to the Approval queue
- The invoice has a purchase order and goods receipt note in the system

## Steps

### 1. Open invoice INV-1042 from the approval queue  `00:02`
- **Where:** INV-1042 row in Invoices awaiting your approval
- **You should see:** The invoice detail page shows vendor, amount, GSTIN and remit-to details

![Step 1](screenshots/step_01.png)

### 2. Click Match PO  `00:06` 🔒 *screenshot redacted*
- **Where:** Match PO button
- **You should see:** A green '3-way match passed' panel appears and PO number shows PO-7781

![Step 2](screenshots/step_02.png)

### 3. Review the 3-way match result before approving  `00:08` 🔒 *screenshot redacted*
- **Where:** 3-way match panel
- **You should see:** PO, GRN-3310 and Invoice all show a tick

![Step 3](screenshots/step_03.png)

### 4. Enter an approval comment that cites the PO and GRN  `00:11`
- **Where:** Approval comment box
- **Enter:** `Matched PO-7781 and GRN-3310. Qty and price within tolerance.`
- **You should see:** The comment appears in the box

![Step 4](screenshots/step_04.png)

### 5. Click Approve  `00:17`
- **Where:** Approve button
- **You should see:** A confirmation dialog asks to approve INV-1042

![Step 5](screenshots/step_05.png)

### 6. Click Confirm on the approval dialog  `00:20` 🔒 *screenshot redacted*
- **Where:** Confirm button
- **You should see:** The queue shows INV-1042 as Approved and a toast confirms the payment run date

![Step 6](screenshots/step_06.png)

## Open questions for the process owner
- [ ] Is there an amount limit above which a second approver is required?
- [ ] What should the approver do when the 3-way match fails (who gets the exception)?

## Quality checks

| Severity | Check | Step | Detail |
|---|---|---|---|
| info | OPEN_QUESTIONS |  | 2 open question(s) for the process owner |
| info | PII_PROPAGATED | 4 | Found the redacted data from an earlier step on this screen; applied the same blur |
| info | PII_PROPAGATED | 5 | Found the redacted data from an earlier step on this screen; applied the same blur |
| warn | SAME_SCREEN | 4 | Steps 3 and 4 have near-identical screenshots (diff 0.91); check timestamps |

---
<sub>Tokens in/out: 18,103/648 · est. cost $0.0062 · 0.0s</sub>