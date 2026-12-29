# Dashboard QA · 6 screenshots

**1 send · 1 fix first · 4 blocked**

![Contact sheet](contact_sheet.png)

## DSH-02 · BLOCK
- **Last week's data:** Shows period '8-14 Dec 2026', expected '15-21 Dec 2026' (Data refreshed 15 Dec 2026, 06:00)
- **KPI off the source:** Revenue shows ₹ 4.66 Cr, source says 4.82 Cr; matches last period's figure, so the refresh likely failed
- **KPI off the source:** Orders shows 59,600, source says 61,240; matches last period's figure, so the refresh likely failed
- **KPI off the source:** Return rate shows 6.2%, source says 6.1%; matches last period's figure, so the refresh likely failed
- **Bar labels off the source:** 4 of 4 bar labels differ from the source (North labelled 1.25, source says 1.32, …)

## DSH-04 · BLOCK
- **Bar drawn at wrong height:** North bar is drawn 30% shorter than its label 1.32 (label may be typed over)

## DSH-05 · BLOCK
- **Region missing:** West missing from 'Revenue by region (₹ Cr)' (a filter left on?)
- **KPI off the source:** Revenue shows ₹ 3.65 Cr, source says 4.82 Cr
- **KPI off the source:** Orders shows 46,800, source says 61,240

## DSH-06 · BLOCK
- **KPI off the source:** Return rate shows 0.6%, source says 6.1%; off by a power of ten, likely a number-format error

## DSH-03 · FIX
- **Axis doesn't start at 0:** Bar chart y axis starts at 0.8, not 0, so differences look bigger than they are

## DSH-01 · SEND
- Matches the source data
