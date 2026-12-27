# Line items and formulas

The CSV has one row per line item and one column per year, oldest first. Lines
starting with `#` are ignored. Use one unit throughout (for example INR lakh).

## Line items

| Key | Required | Notes |
|---|---|---|
| revenue | yes | Net revenue from operations |
| cogs | yes | Cost of goods sold (materials, direct labour, manufacturing overhead) |
| operating_expenses | yes | Other operating costs, excluding depreciation and interest |
| other_income | no | Added to EBITDA when EBITDA is not given |
| depreciation | yes | Depreciation and amortisation |
| interest_expense | yes | Finance costs |
| tax | no | Used to derive PAT when PAT is not given |
| ebitda, pbt, pat | no | If given, used as is instead of derived |
| cash | yes | Cash and equivalents |
| receivables | yes | Trade receivables |
| inventory | yes | |
| current_assets | yes | Including cash, receivables and inventory |
| current_liabilities | yes | Including short-term debt and payables |
| payables | yes | Trade payables |
| total_debt | yes | Short plus long-term borrowings |
| total_equity | yes | Shareholders' funds |
| total_assets | no | |
| cfo | no | Cash flow from operations (needed for FCF and cash conversion) |
| capex | no | Purchase of fixed assets, as a positive number |
| principal_repayment | no | Scheduled loan repayment in the year (needed for DSCR) |

## Formulas

| Ratio | Formula |
|---|---|
| EBITDA | revenue - cogs - operating_expenses + other_income |
| EBIT | EBITDA - depreciation |
| PAT | EBIT - interest_expense - tax |
| ROE | PAT / closing equity |
| ROCE | EBIT / (equity + debt) |
| Current ratio | current assets / current liabilities |
| Quick ratio | (current assets - inventory) / current liabilities |
| Net debt / EBITDA | (debt - cash) / EBITDA |
| Interest coverage | EBIT / interest |
| DSCR | EBITDA / (interest + principal repayment) |
| DSO, DIO, DPO | receivables x 365 / revenue; inventory x 365 / cogs; payables x 365 / cogs |
| Cash conversion cycle | DSO + DIO - DPO |
| Free cash flow | CFO - capex |
| Cash conversion | CFO / EBITDA |

Closing balances are used, not averages, so ratios for a fast-growing company
look slightly worse than average-based ones. Say so when growth is above 20%.

## Reading the result

- **Growth funded by working capital:** revenue up, DSO and DIO up, CFO down,
  debt up. The business may be selling to weaker customers or on longer terms.
- **Margin squeeze:** gross margin down with flat volumes points to input costs
  or pricing pressure; EBITDA margin down with stable gross margin points to
  overheads.
- **Debt service:** interest coverage under 2x or DSCR under 1.2x means a bad
  quarter could miss a repayment.
