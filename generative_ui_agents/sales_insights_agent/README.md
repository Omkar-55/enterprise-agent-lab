# Sales insights agent (A2UI)

Ask a sales question in plain English. Instead of a paragraph of numbers, the agent answers with a **small live dashboard**: KPI tiles, a narrative, a chart and a table, plus filters you can change. Changing a filter doesn't start a new chat turn; the agent updates the same dashboard in place.

![Revenue by region for Q3 2026: KPI tiles, year-on-year chart and filters](docs/screenshot.png)

*Revenue by region for Q3 2026: KPI tiles, year-on-year chart and filters. Captured from the running app in mock mode, without a model.*

Built on [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) with **three component catalogs on one surface**: the A2UI basic catalog, the official VegaChart catalog, and a custom insights catalog (KPI tile, data table, status badge).

## The problem

Sales and ops leaders ask the same kinds of questions every week ("How did South do last quarter?", "Is quick commerce still growing?"). Today the answer is either a static BI dashboard that doesn't quite match the question, or an analyst's Slack message a day later. Text-only chatbots return numbers in sentences that are hard to compare and impossible to filter.

**Users:** regional sales managers, category heads, finance business partners. Data in this demo is synthetic: a consumer goods company selling across India, Jan 2025 to Dec 2026, four regions, four channels (general trade, modern trade, e-commerce, quick commerce) and four categories.

## What it does

- **Understands the question** as a query: metric (revenue, units, gross margin %, target attainment %), view (by region, channel, category or month), period and filters.
- **Computes every number in code** from a small semantic layer. The model plans the query; it never writes figures, so the narrative can't contradict the chart.
- **Answers with a dashboard**: total with year-on-year change, top and bottom segments, a plain-English insight, a chart and table in tabs.
- **Explore without retyping**: metric, view, period and filter controls. Pressing **Update** sends an A2UI `action`; the agent replies with `updateDataModel` (new numbers) and `updateComponents` only for the handful of components whose settings change. The layout is never re-sent.

Try these (also one click in the app):

| Question | What you get |
|---|---|
| How did revenue do by region last quarter? | Q3 2026 vs Q3 2025 by region; South leads |
| Quick commerce trend this year | Monthly line, 2026 vs 2025, about +64% |
| Which channel has the best margin in Q4? | Margin % by channel, change in points |
| Target attainment by region for 2026 | Which regions are below target |
| Units by category in the East region, H2 | Shows the East slowdown planted in the data |

## Architecture

```mermaid
sequenceDiagram
    participant U as User
    participant R as Browser (A2UI renderer)
    participant A as Agent (FastAPI)
    participant P as Planner (rules or LLM)
    participant S as Semantic layer (CSV)
    participant V as a2ui-core validator
    U->>R: "Revenue by region last quarter?"
    R->>A: POST /api/turn {message}
    A->>P: question
    P-->>A: Query {metric, view, period, filters}
    A->>S: run(Query)
    S-->>A: totals, groups, year-on-year
    A->>V: createSurface (basic + VegaChart + insights catalogs)
    V-->>A: valid
    A-->>R: A2UI messages
    U->>R: picks South, presses Update
    R->>A: A2UI action {apply_filters, context: /query}
    A->>S: run(new Query)
    A-->>R: updateComponents (4 parts) + updateDataModel
```

## Run it

```bash
cd generative_ui_agents/sales_insights_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8102
```

Open http://localhost:8102. Charts load Vega-Lite from a CDN, so they need internet; the table tab works offline. Without a key the agent runs in mock mode with a rule-based planner.

Regenerate the data with `python data/generate_data.py` (deterministic).

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

6 tests: rule planning, semantic layer consistency (group sums equal the total, year-on-year periods, the planted East slowdown), the question then filter-update flow (checks that only `updateComponents` + `updateDataModel` come back), first-turn edge cases, LLM output normalisation and LLM failure fallback. The renderer test in `../a2ui_kit/web/tests` renders this surface in jsdom and checks the chart spec, tabs and the filter action.

## PM notes

**Why generative UI here, not just a chatbot or a dashboard**

| | Static BI dashboard | Text chatbot | **Generative UI agent** |
|---|---|---|---|
| Matches the exact question | Sometimes | Yes | Yes |
| Comparable, scannable output | Yes | No | Yes |
| Follow-up exploration | Filters only | Retype the question | Filters on the answer |
| Numbers you can trust | Yes | Risky (model writes numbers) | Yes (code computes them) |
| Time to answer | Find the right dashboard | Seconds | Seconds |

**Success metrics**

| Metric | Target to test |
|---|---|
| Questions answered without an analyst | 70% of weekly ad-hoc requests |
| Query plan accuracy (metric, view, period, filters all right) | ≥ 95% on the eval set |
| Filter interactions per answer | > 1 means people explore instead of re-asking |
| Numeric errors in answers | Zero, by design; monitor anyway |
| Time from question to decision | Self-reported, before vs after |

**Risks**

| Risk | Mitigation |
|---|---|
| Wrong query plan ("last quarter" read as Q4) | Plan is visible in the filter panel, so the user sees and fixes it; eval set covers relative dates |
| Model invents numbers | It can't: numbers come from `semantic.py` and the narrative is built from them |
| Metric definitions drift from finance's | One semantic layer, one definition per metric; YoY comparison chosen because the business is seasonal |
| Unbounded questions ("why did East drop?") | Out of scope for this version; a next step is a root-cause tool that decomposes the change by channel and category |
| Data access across regions | Production version should filter by the user's entitlements before the query runs |

**Eval ideas**

- 150 real-style questions with gold query plans, scored per field, per model (DeepSeek via OpenRouter vs others), tracked per prompt version.
- Relative-time cases ("last quarter", "this year", "H2") pinned to a fixed "today".
- Ambiguity cases where the right answer is to ask ("best region" by revenue or by growth?).
- UX check: do users find the filter panel or keep retyping? Log `apply_filters` vs new questions.

**What I'd build next:** a "why did this change?" decomposition, saved views, scheduled digests, and row-level security from the identity provider.

## Files

| File | Role |
|---|---|
| `data/generate_data.py`, `data/sales.csv` | Deterministic synthetic sales data (1,536 rows) |
| `semantic.py` | Metrics, dimensions, periods, query execution and formatting |
| `planner.py` | Rule planner and LLM planner, both normalised to a valid `Query` |
| `agent.py` | Builds the surface, handles `apply_filters`, writes the narrative and Vega-Lite spec |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
