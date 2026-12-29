---
name: bank-statement-underwriting
description: Analyzes a bank statement (CSV export) for loan underwriting and produces a credit memo - monthly cash flow, average balance, recurring salary or business income, existing EMIs and rent, cheque or NACH bounces, cash-deposit share, unexplained large credits, FOIR and the largest new EMI that fits policy. Use when a user shares a bank statement and asks about loan eligibility, creditworthiness, affordability, FOIR, EMI capacity, bounces, or wants an underwriting or credit summary for a salaried or small-business borrower. For a company's P&L and balance sheet ratios use financial-ratio-review.
license: MIT
compatibility: Needs Python 3.9+ (standard library only). Works in Claude Code, Claude.ai skills and any agent that can run a local script.
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: lending
---

# Bank statement underwriting

Turn a raw bank statement into a credit memo a loan officer can act on. The
numbers come from a deterministic script, so they are the same on every run.
Your job is to run it, read the result, and write the judgement around it.

## Steps

1. **Get the file.** A CSV export with a date, narration, debit, credit and
   (ideally) balance column. Common bank headers such as `Txn Date`,
   `Withdrawal Amt.`, `Deposit Amt.`, `Closing Balance` are recognised. If the
   user has a PDF, convert it to CSV first and tell them which rows you could
   not read.
2. **Ask for the proposed EMI** if the user is assessing a specific loan and
   has not said it. If they do not know, run without it and report the
   "max new EMI within policy" figure instead.
3. **Run the analyzer:**
   ```bash
   python3 scripts/analyze_statement.py STATEMENT.csv --proposed-emi 25000 --format md
   ```
   Use `--format json` when you need to compute something further. Use
   `--policy my_policy.json` if the user gave their own thresholds (copy
   `assets/policy.json` and edit).
4. **Check the detections before you trust them.** Read `recurring_income` and
   `fixed_obligations`. The script groups by counterparty name, so:
   - a salary paid by two different entity names shows up as two incomes;
   - a loan EMI paid by UPI to a person can be missed;
   - a recurring transfer to a family member can look like an obligation.
   If anything looks wrong, say so and recompute FOIR by hand in the memo.
5. **Write the memo** using the layout below. Every flag in the output gets a
   line with what to ask the borrower for (see
   [references/underwriting_rules.md](references/underwriting_rules.md)).

## Memo layout

```
## Credit memo: <borrower or file name>
Recommendation: <within policy | approve with conditions | refer to credit officer>
One-paragraph summary: income, obligations, FOIR, the single biggest risk.

| Metric | Value |  (copy from script output)

### Risks and what to ask for
- <flag>: <evidence from the statement> -> <document to request>

### Affordability
Proposed EMI vs max EMI within policy; a suggested amount or tenure if it does not fit.

### Detection notes
Anything you corrected from the script's grouping, and why.
```

## Rules

- Never state that a loan is approved or rejected. The output is a screening
  aid; a credit officer decides.
- Do not infer the borrower's caste, religion, health or other protected traits
  from narrations, and do not use them in the memo.
- Quote amounts in the statement's currency. Do not round FOIR across the
  policy line (49.9% is not "50%, so it fails").
- Bank statements are personal financial data. Do not paste raw rows into
  anything other than the memo the user asked for.

## Examples

`examples/` has two synthetic statements (all names invented):

| File | Story | Expected recommendation |
|---|---|---|
| `salaried_statement.csv` | Salaried, home + car loan, rent | Existing FOIR just under 50%; a 25k EMI does not fit, ~7k does |
| `stressed_msme_statement.csv` | Shop owner, two business loans | Refer: FOIR 90%, 2 NACH bounces, 32% cash, one large RTGS credit |
