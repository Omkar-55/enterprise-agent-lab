# Exception playbook

What each exception means, who owns it and what a good next step looks like.
Thresholds are in `assets/thresholds.json`.

| Type | Meaning | Owner | Severity rule | Good next step |
|---|---|---|---|---|
| STOCKOUT_RISK | Stock runs out before any open supply lands | demand-planning | always critical | Expedite, transfer stock from another DC, or allocate stock to top customers |
| SHIPMENT_DELAYED | Carrier ETA moved by >= `shipment_delay_days` | logistics | critical if the SKU runs out before the new ETA; high if slip >= 5 days | Recovery plan from the carrier; air-freight the next order if critical |
| PO_LATE | Promised date passed, PO not received | procurement | with a revised date: critical if it lands after stock-out, high if within 3 days of it; without one: by days of cover (<7 critical, <14 high) | Firm ship date; second source if critical |
| PO_SHORT_SHIP | Received under ordered by more than `short_ship_tolerance` | procurement | medium | Back-order or cancel? Reorder the gap |
| TRACKING_STALE | No carrier scan for `stale_scan_hours` | logistics | medium | Confirm location; often the first sign of a delay |
| PO_MISSING_DATE | Open PO without a promised date | master-data | medium | Get and record a confirmed date |
| BELOW_SAFETY_STOCK | Under safety stock but supply lands in time | demand-planning | low | Watch |
| EXCESS_STOCK | Cover over `excess_cover_days` | demand-planning | low | Pause open POs, move stock |

## Root-cause buckets

- **supplier**: late, short or missing deliveries. Track with OTIF.
- **carrier**: transit delays, lost tracking.
- **planning**: demand outran the plan, or safety stock and lead times are set wrong.
- **data**: the system is missing a date or quantity; fix the record before judging anyone.

## Writing to suppliers and carriers

Chase notes are short and factual: PO or shipment number, what was promised,
what happened, what you need and by when. No blame, no threats. A chase that
mentions penalties or contract terms goes to the procurement lead to send.
