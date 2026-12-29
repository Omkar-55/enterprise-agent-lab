---
name: financial-ratio-review
description: Reviews a company's financial health from multi-year P&L, balance sheet and cash flow figures - computes growth, margins, ROE, ROCE, liquidity, leverage, interest coverage, DSCR, DSO/DIO/DPO, cash conversion cycle and free cash flow for every year, rates the latest year green, amber or red against sector bands, flags adverse trends, and writes a credit or vendor-risk note. Use when a user shares financial statements or an annual report extract and asks for a ratio analysis, financial health check, credit review, counterparty or supplier due diligence, or whether a company can service more debt. Works from a company's financial statements; for a borrower's bank statement transactions use bank-statement-underwriting.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: corporate-finance
---

# Financial ratio review

Use this for a corporate borrower, a key supplier or a large customer you are
about to give credit to. The script makes the numbers consistent; you explain
what they mean together.

## Steps

1. **Build the input CSV** in the shape described in
   [references/line_items.md](references/line_items.md): one row per line
   item, one column per year, oldest first, one unit throughout. If the user
   gave a PDF or a pasted table, map their captions to the keys and show the
   mapping. Leave out a line you cannot find rather than guessing it; the
   script tells you if a required one is missing.
2. **Pick the sector bands**: `manufacturing`, `retail`, `saas` or `default`
   (see `assets/sector_bands.json`). Say which you used.
3. **Run:**
   ```bash
   python3 scripts/ratios.py financials.csv --sector manufacturing --format md
   ```
4. **Write the note:**
   - **Verdict** in one line: sound, watch or weak, and the main reason.
   - **The story** in three to five sentences, connecting ratios rather than
     listing them (see "Reading the result" in the reference). For example:
     growth is funded by debt because customers pay later.
   - **Red and amber ratios** with the latest value and the band.
   - **What to ask management**: one question per red item.
   - **Limits:** closing balances, missing years, one-off items.

## Rules

- Never change a figure to make a ratio look reasonable. If a number looks
  wrong (for example negative inventory), say so and ask.
- Bands are a screening aid, not a lending policy. Do not say "approve" or
  "reject".
- Keep the user's unit and currency. Do not convert unless asked.

## Example

`examples/components_maker_financials.csv` is a synthetic auto-components
maker (INR lakh, FY2024 to FY2026). With manufacturing bands it rates
**weak**: revenue grew 17-19% a year, but customers now take 90 days to pay
(61 before), cash from operations fell from 79% of EBITDA to 11%, free cash
flow turned negative, and interest coverage dropped from 4.8x to 1.7x as debt
more than doubled.
