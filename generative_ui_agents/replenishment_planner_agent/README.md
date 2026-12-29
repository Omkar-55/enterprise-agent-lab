# Replenishment planner agent (A2UI)

A weekly ordering assistant for one warehouse. It works out how much of each product to order from the last 28 days of sales, the supplier's delivery time and how reliable it is, and the service level the planner chooses. It rounds to case packs and supplier minimums, caps orders by shelf life and storage space, leaves one-off spikes out of the forecast, and flags stockout risks and excess stock. The planner changes settings in plain words, decides on the flagged products, and gets purchase order drafts grouped by supplier. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`.

> Demo only. Products, suppliers, stock and sales are invented (generated with a fixed seed). No purchase order is sent.

![Next week's plan with decision cards for flagged products (top of the page)](docs/screenshot.png)

*Next week's plan with decision cards for flagged products (top of the page). Captured from the running app in mock mode, without a model.*

## The problem

Replenishment planners spend Monday morning in a spreadsheet: pull sales, pull stock, apply a reorder rule, then fix everything the rule gets wrong. A festival promo inflates next week's order. A fresh product gets ordered for a week it can't last. A supplier minimum forces three months of stock. A slow supplier causes a stockout the rule didn't see coming. Raising the service level is a guess about cost, because nobody can see what it adds to the order.

**Users:** supply and replenishment planners (primary), category managers who approve large orders, and finance watching how much cash sits in stock.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Plan | Products to order, order value, stockout risks, service level | `KpiTile` |
| Needs a decision | A card for each flagged product with the reasons; order as suggested, a custom quantity, or skip | `List` **template**; `ChoicePicker` and `TextField` with item-relative bindings |
| Full plan | Demand, stock and on order, days of cover, reorder point, order and value per product | `DataTable` |
| Settings | Service level chips and which product spikes to count; Recalculate | `ChoicePicker` chips, multi-select |
| Change in words | "Go to 98% service level", "keep the ghee spike in the forecast" | `updateDataModel`; the reply says what it costs and the biggest changes |
| PO drafts | One draft per supplier; large ones need the category manager | New surface; custom quantities checked on the server |

## The maths (`inventory.py`)

| Step | Rule |
|---|---|
| Demand | Mean and standard deviation of daily sales over 28 days |
| Spikes | If the last 7 days are far above the 21 before (statistically, and at least 1.5×), they're left out of the forecast unless the planner says to count them |
| Safety stock | z × √(lead time × demand variance + demand² × lead-time variance), with z from the service level (90, 95, 98 or 99%) |
| Reorder point | Demand × lead time + safety stock |
| Order | Up to reorder point + demand until the next order (7 days, or 1 day for fresh goods), minus stock and on order |
| Rounding | Up to whole case packs, and at least the supplier minimum (flagged when the minimum is far above the need) |
| Caps | No more than can be sold before it expires; no more than fits in storage |
| Flags | Stockout risk when stock lasts less than the delivery time; excess above 60 days of cover |
| Approval | A supplier order above ₹2,50,000 needs the category manager |

In the example: ghee had a festival spike that would have more than doubled its order; milk and curd are ordered daily and capped by shelf life; filter coffee has 110 days of stock and orders nothing; noodles and detergent will run out before a delivery can arrive.

## Architecture

```mermaid
flowchart LR
    H[28 days of sales,<br/>stock, suppliers] --> S[Spike check]
    S --> F[Forecast<br/>mean + spread]
    F --> SS[Safety stock<br/>+ reorder point]
    SS --> O[Order qty: case packs, minimums,<br/>shelf life, space]
    O --> U[Plan surface<br/>KPIs, decision cards, full plan, settings]
    M[Planner's words] --> I{Read instruction}
    I -->|mock| R[Rules]
    I -->|LLM| L[OpenRouter / DeepSeek / others] --> V[Only real settings and products]
    R & V --> SS
    U -->|decisions| P[Server checks custom quantities] --> PO[PO drafts by supplier<br/>approval over the limit]
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| What the planner's instruction means | Model (or rules), limited to real settings | Planners talk; a typo can't invent a setting |
| Quantities, caps, flags | `inventory.py` | Arithmetic should be exact and explainable |
| Service level and whether a spike counts | The planner | Business judgement about risk and promotions |
| Orders above the limit | Category manager | Cash and supplier relationships |

## Run it

```bash
cd generative_ui_agents/replenishment_planner_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8113
```

Open http://localhost:8113 and click **Plan next week**. Then **98% service level** to see what extra safety costs, and **Keep the ghee spike** to see why spikes are left out by default. On **Needs a decision**, set ghee to a custom 100 (refused: cases of 12, minimum 120), then 132, skip noodles, and create the PO drafts.

Without a key, instructions are read with rules. With a key, the model reads them, and only the four service levels and real product codes can come out of it; a service level the planner didn't write is ignored.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

8 tests: every order respects case packs, minimums, shelf life and space; spike, excess and stockout flags; a higher service level costs more; the rule reader; changes in words updating the plan in place and Recalculate restoring it; PO drafts with custom quantity checks and approvals; the model reader limited to real settings; and fallback when the model fails.

**Not tested:** this hasn't run against a live model yet, so how well it reads real planner instructions is unmeasured. The forecast is a 28-day average, not a forecasting model, and lead-time variability is a fixed number per supplier.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Stockouts (lost sales days) | Service | −30% |
| Days of inventory on hand | Cash | −15% at the same service level |
| Fresh-goods waste | Cost and sustainability | −25% |
| Planner time per weekly cycle | Productivity | Hours to under 30 minutes |
| Share of suggested quantities accepted | Trust | 80%+; read every override |

**Risks**

| Risk | Mitigation |
|---|---|
| A real trend gets treated as a spike | The spike is shown with numbers; one tap or one sentence counts it |
| Service level raised without seeing the cost | The reply states the change in order value |
| Model changes a setting nobody asked for | Only real settings, and a service level must appear in the message |
| Big orders go out without review | Drafts only, with the category manager above the limit |
| Bad master data (case pack, lead time) | Caps and flags make odd results visible; real use needs data checks |

**Eval ideas**

- Backtest 26 weeks of real sales: stockouts and stock levels from this planner vs what was actually ordered.
- Spike detection precision on known promotions vs real demand shifts.
- 150 planner instructions from chat history, labelled; accuracy of the reader.

**What I'd build next:** a proper forecast (seasonality, promotions calendar), multi-warehouse transfers before buying, supplier fill-rate in the lead-time variance, and a budget cap that trades off across products.

## Files

| File | Role |
|---|---|
| `inventory.py` | Catalog, sales history, spike check, safety stock, reorder point, order rules, flags |
| `intake.py` | Rule and model readers for planner instructions |
| `agent.py` | Plan surface, settings changes in words, decision cards, PO drafts |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
