# Media mix planner agent (A2UI)

A campaign budget planner for marketing teams. Paste the brief; the agent splits the budget across channels to get the most of what the campaign is for (first purchases or reach), within each channel's limits, and shows why with response curves. The marketer can try their own split with sliders and see exactly what it costs against the optimised one, then submit with the reviews it needs. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`.

> Demo only. Channels, response curves and costs are invented. Nothing is booked with any media seller.

![Media plan for ₹50 lakh optimised for first purchases: KPIs, allocation chart and channel table](docs/screenshot.png)

*Media plan for ₹50 lakh optimised for first purchases. Captured from the running app in mock mode, without a model.*

## The problem

Budget splits are usually last year's split plus negotiation. Nobody can say what moving ₹5 lakh from video to quick-commerce ads would do, because the effect of spend isn't linear: the first lakh in a channel buys a lot, the tenth much less. So plans over-spend where a channel is already saturated and under-spend where the next rupee would work hardest, and the brand-safety and approval steps get remembered late.

**Users:** brand and performance marketers (primary), marketing heads and the CMO who approve budgets, and brand safety reviewing creators.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Brief | Budget, goal (first purchases or reach), weeks and product read from the brief | Rules or the model; the budget must appear in the brief |
| Plan | Budget, first purchases, people reached, cost per first purchase; allocation chart and channel table | `KpiTile`, official `VegaChart` catalog, `DataTable` |
| Try your split | One slider per channel; compare shows your split next to the optimised one in the chart | `Slider`s; `updateDataModel` redraws the chart with both plans |
| Response curves | What each channel returns for each extra lakh | Second `VegaChart` |
| Change the goal | "Optimise for reach instead" re-plans the same budget | `updateDataModel` |
| Submit | Blocks splits outside channel limits; lists the reviews needed | Server checks |

## How the plan works (`mix.py`)

| Part | Rule |
|---|---|
| Response curve | result = ceiling × (1 − e^(−spend / scale)) per channel, for first purchases and for reach |
| Optimiser | Start every channel at its minimum share, then add ₹50,000 at a time to whichever channel gains most from the next step, up to its maximum |
| Limits | Minimum and maximum share per channel (search 5–20%, creators 0–15%, and so on) |
| Reviews | Any creator spend needs brand safety to review each creator; budgets above ₹40 lakh need the CMO |
| Your split | Shares rounded to ₹50,000 steps; up to ₹1 lakh of rounding goes into the biggest channel |

For the example brief, the plan favours social and quick-commerce ads when the goal is first purchases, and moves money to video and outdoor when the goal is reach. An even split loses about 5% of first purchases and breaks the creators' 15% cap.

## Architecture

```mermaid
flowchart LR
    B[Brief] --> I{Read brief}
    I -->|mock| R[Rules]
    I -->|LLM| L[OpenRouter / DeepSeek / others] --> G[Budget must appear<br/>in the brief]
    R & G --> O[Optimiser<br/>marginal gain per ₹50,000]
    C[Channel curves + limits] --> O
    O --> U[Plan surface<br/>KPIs, charts, table, sliders]
    U -->|Compare my split| T[Your split vs optimised]
    T --> U
    U -->|Submit| K[Limits block, reviews listed]
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| What the brief says | Model (or rules), budget grounded | Briefs are free text; a budget nobody wrote can't appear |
| The optimised split | `mix.py` | Arithmetic on curves the team owns and can audit |
| The final split | The marketer | The curves don't know everything (a festival, a partner deal) |
| Creator spend and big budgets | Brand safety and the CMO | Reputation and money |

## Run it

```bash
cd generative_ui_agents/media_mix_planner_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8114
```

Open http://localhost:8114 and click **₹50 lakh, trial**. On **Try your split**, set every channel to about 17% and press **Compare my split** to see what an even split costs and which limit it breaks. Then **Optimise for reach** to see the split change. The charts load Vega from a CDN; without internet the tables still work.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

8 tests: the brief reader, diminishing returns and the optimiser beating an even split within limits, the goal changing the split, the plan surface and comparing a split, submit blocking and listing reviews, switching goal in words, the model's budget having to appear in the brief, and fallback when the model fails.

**Not tested:** this hasn't run against a live model yet, so reading real briefs is unmeasured. The response curves are invented; a real team would fit them from past campaign data.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Cost per first purchase vs last campaign | Efficiency | −10–15% |
| Plans where the marketer changed the split, and by how much | Trust in the optimiser | Track; read the reasons |
| Time from brief to approved plan | Speed | Days to hours |
| Creator spend live before brand-safety review | Risk | Zero |

**Risks**

| Risk | Mitigation |
|---|---|
| Curves are wrong, so the "optimal" split is wrong | Curves are shown; the marketer can override; refit after every campaign |
| Spreading money to dozens of tiny line items | ₹50,000 steps and per-channel minimums |
| Brand-safety step forgotten | Listed on submit whenever creators get any money |
| Model invents a budget | Budget must appear in the brief |

**Eval ideas**

- Backtest: fit curves on past campaigns, hold one out, compare its actual results with what the planner predicted.
- 100 real briefs labelled with budget, goal and weeks; accuracy of the reader.
- Marketer study: optimised vs hand-built splits on the same brief, judged by the next campaign's results.

**What I'd build next:** curves fitted from the team's own data, flighting by week (heavier before the festival), frequency caps, and a link from the approved plan to booking.

## Files

| File | Role |
|---|---|
| `mix.py` | Channels, response curves, optimiser, limits and reviews |
| `intake.py` | Rule and model readers for the brief |
| `agent.py` | Plan surface with charts, sliders, compare, goal switch, submit |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
