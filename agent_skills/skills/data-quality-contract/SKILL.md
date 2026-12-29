---
name: data-quality-contract
description: Checks a dataset against its data contract before it is published or loaded - primary key uniqueness, required fields, types, allowed values (exact, so stray whitespace fails), business ranges, patterns, references to another table, freshness and row-count change vs the previous run - reports failures with counts and example row numbers, and decides publish, publish with warnings or block; also drafts a contract from a sample file. Use when a user shares a CSV extract or table dump and asks to validate it, check data quality, write data quality rules or a data contract, or find out why a pipeline load or dashboard number looks wrong. For SQL whose logic may not match a metric's definition, use metric-definition-check.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: data-engineering
---

# Data quality contract

Bad data is cheapest to stop at the door. This skill checks a file against
the producer's contract and gives a clear publish or block decision, with
row-level evidence the producer can act on.

## Steps

1. **No contract yet?** Draft one:
   ```bash
   python3 scripts/dq.py profile data.csv > draft_contract.json
   ```
   Then replace observed ranges with business limits, decide allowed values,
   keys, references and severities with the user, following
   [references/contract_guide.md](references/contract_guide.md). A profile of
   one sample is not a contract.
2. **Run the checks:**
   ```bash
   python3 scripts/dq.py check data.csv --contract contract.json \
     --previous previous_run.json --as-of 2026-12-29T09:00:00+05:30 --format md
   ```
   Reference files in the contract are resolved next to the contract file.
3. **Report:** the decision first, then each failed check with the count and
   example rows (row numbers are file lines, header = line 1), the likely
   cause in one line (typo, upstream join, timezone), and who should fix it.
   Show the offending values from the example rows.

## Rules

- Never edit the data to make checks pass; report and let the producer fix it.
- Do not loosen a contract rule because today's file breaks it, unless the
  user confirms the business rule changed.
- Datasets can hold personal data. Quote only the fields needed to show the
  problem.

## Example

`examples/loan_disbursals.csv` is a synthetic day of 180 loan disbursals with
seven planted problems. The result is **block**:

| Problem | Example |
|---|---|
| Duplicate loan id | line 12 |
| Empty customer id | line 24 |
| Customer id not in the customer table | line 62 |
| Negative amount | line 37 |
| Interest rate of 240% (a slipped decimal) | line 85 |
| Status `'DISBURSED '` with a trailing space | line 50 |
| Malformed IFSC (warning only) | line 73 |
