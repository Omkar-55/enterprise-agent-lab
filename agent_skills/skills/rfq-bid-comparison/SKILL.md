---
name: rfq-bid-comparison
description: Compares supplier quotes for a request for quotation on landed, like-for-like cost - converts quotes per box, dozen, drum, kg or litre to the quantity asked for, rounds to whole packs and minimum order quantities, adds freight, converts currencies with a rates file, values payment terms at a cost of capital, and flags missing items, units it cannot compare, expired quotes and lead times that miss the required-by date - then ranks the suppliers that can be compared and shows the cheapest split award. Use when a user shares an RFQ and supplier quotes or bids and asks which supplier to pick, whether a quote is really cheaper, how to compare bids in different units or currencies, or for a bid tabulation or award recommendation. For checking supplier invoices against purchase orders after the award, use invoice-three-way-match; for onboarding a new supplier, use vendor-onboarding-checks.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: procurement-sourcing
---

# RFQ bid comparison

The lowest unit price on a bid sheet is often not the lowest cost. One
supplier quotes per box of 100, another per dozen; one adds freight, another
needs a minimum order, another is cheaper but arrives after the date the site
needs it. This skill puts every quote on the same footing before anyone picks.

## Inputs

- `rfq.csv`: item_id, description, qty, unit, required_by.
- `quotes.csv`: supplier, item_id, unit_price, and where known quote_unit,
  pack_size (how many RFQ units one quote unit holds), moq, currency,
  freight (once per supplier), lead_time_days, payment_terms_days,
  valid_until.
- `--fx rates.json`: rates to the base currency. `assets/fx.example.json` holds
  placeholders, not real rates.
- `assets/sourcing_policy.json`: base currency, default payment terms and the
  cost of capital used to value longer terms.

## Steps

1. Run:
   ```bash
   python3 scripts/compare_quotes.py rfq.csv quotes.csv --fx rates.json --as-of 2026-12-29 --format md
   ```
2. Read [references/bid_review.md](references/bid_review.md).
3. Deliver:
   - the ranked table of comparable suppliers with landed and effective cost;
   - each supplier left out and why, with the question to send them (for
     example, the pack size for a per-pair quote);
   - the split award, if it saves money, with its extra cost in purchase
     orders and freight;
   - a recommendation, with the lead time and quote expiry it depends on.

## Rules

- Never convert a unit the script cannot compare. Ask the supplier.
- Exchange rates in the example file are placeholders; ask for the rates to use.
- Recommend only. Do not issue purchase orders or tell suppliers the result.

## Example

`examples/` has an RFQ for four safety and cleaning items and quotes from four
suppliers. As of 29 Dec 2026, with the placeholder rates:

- **Lowest comparable cost:** Apex Industrial Supply at INR 2,78,000, gloves
  quoted per dozen and degreaser per 20-litre drum.
- **Second:** Shieldwell Safety at 3,01,000 landed, 2,99,516 after its 45-day
  terms.
- **Late:** GlobalGuard Imports' 35-day lead time misses the 25 January date,
  and its helmet line is lifted to a 500-piece minimum.
- **Not comparable:** Metro Hygiene Co quoted gloves per pair and only two
  items; a split award with its degreaser saves 3,500.
