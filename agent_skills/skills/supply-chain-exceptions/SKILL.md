---
name: supply-chain-exceptions
description: Builds the daily supply chain exception report from purchase order, inventory and shipment data - late and short-shipped POs, delayed shipments, tracking that went quiet, SKUs that will stock out before replenishment lands, stock below safety level and excess stock - with severity driven by stock-out impact, a root-cause bucket and owner team for each, supplier OTIF, and drafted chase notes. Use when a user shares PO, inventory or shipment extracts and asks what needs attention, which suppliers or carriers are late, what will stock out, or for a daily exceptions or control-tower summary.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: supply-chain
---

# Supply chain exceptions

A planner's morning starts with "what broke overnight and what matters most".
The script finds and ranks the exceptions; you turn them into a short brief
with owners, actions and draft chase notes.

## Inputs

CSV extracts (column names matter; extra columns are fine):

| File | Required columns | Optional |
|---|---|---|
| purchase orders | po_id, supplier, sku, qty_ordered, promised_date | qty_received, revised_date, received_date |
| inventory | sku, on_hand, avg_daily_demand | location, safety_stock, lead_time_days, description |
| shipments | shipment_id, planned_eta | po_id, sku, carrier, origin, destination, current_eta, status, last_scan_at |

If the user's columns have other names, write a renamed copy first and say
which columns you mapped.
- Dates can be ISO or day first (`10/12/2026`, `10-Dec-2026`). Month-first dates
  are not guessed.

## Steps

1. Run the report for the date the user cares about (default: today):
   ```bash
   python3 scripts/exceptions.py --pos pos.csv --inventory inventory.csv \
     --shipments shipments.csv --as-of 2026-12-28 --format md
   ```
2. Read [references/exception_playbook.md](references/exception_playbook.md)
   for what each type means and who owns it.
3. **Link exceptions that share a cause.** A delayed shipment and a stock-out
   risk on the same SKU are one problem with two owners; present them together.
4. Write the brief:
   - **Act today:** every critical and high item, grouped by SKU, with owner
     and action. Lead with the stock-out date when there is one.
   - **This week:** medium items in one line each.
   - **Supplier and carrier scores:** OTIF table from the script, with one line
     on any supplier under 80%.
   - **Draft chase notes** for each critical or high item with an external
     party (supplier or carrier), using the tone rules in the playbook.
5. Say which numbers depend on inputs you could not check (for example,
   average daily demand that looks stale).

## Rules

- Do not send chase notes or change POs; drafts only, unless the user asks.
- Inventory is summed across locations for cover. If one location is short
  while another has excess, say so and suggest a transfer.
- Supplier OTIF only counts lines due by the report date; a supplier with one
  line due is not "bad", say the sample is small.

## Example

The files in `examples/` are a synthetic grocery distributor in Bangalore. At
28 Dec 2026 the report shows:

- **Critical:** sunflower oil. The inbound truck slipped 4 days to 9 Jan, but
  stock runs out about 7 Jan.
- **High:** wheat flour (supplier late, revised delivery lands one day before
  stock-out) and turmeric (supplier late, no revised date, 7.8 days of cover).
- **Medium:** a short shipment (85% fill), a truck with no scan for 86 hours,
  and a PO with no promised date.
