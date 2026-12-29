# Loan offer agent (A2UI 1.0 agent functions)

A customer says how much they need and what they earn. The agent answers with a **loan they can shape**: products that fit their income, sliders for amount and tenure, and an EMI that updates as they drag. Then a Key Fact Statement to read, two consent boxes the customer ticks, and an application reference.

The live numbers use the newest part of [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/): **agent functions**. The EMI tile is bound to `quoteEmi(...)`, a function the renderer can't run. So the renderer sends `callAgentFunction` to the agent, the agent replies with `agentFunctionResponse`, and the tile updates. The Review button's check is an agent function too (`checkAffordability`), so the bank's credit rule stays on the server while the UI still reacts instantly.

> Demo Bank, its products and rates are fictional. Nothing is sent to a lender.

![Personal loan offers with sliders for amount and tenure](docs/screenshot.png)

*Personal loan offers with sliders for amount and tenure. Captured from the running app in mock mode, without a model.*

## The problem

Loan journeys lose people between "how much can I get?" and "what will it cost me?". Static calculators don't know the customer's income or which products they're eligible for. Chatbots answer one number per message. Lenders must also disclose the full cost before the customer signs: in India the RBI requires a Key Fact Statement with the all-in annual percentage rate (APR) for retail loans, and lenders can't charge fees that aren't in it.

**Users:** retail banking customers on web or app; branch and call-centre staff walking a customer through options.

## What it does

| Step | What the customer sees | How |
|---|---|---|
| Intake | If income is missing, a small "about you" form instead of a chat question | Model or rules extract stated numbers only |
| Options | Eligible products with rate, fee, tenure range and the maximum they can borrow | `lending.py`: EMI must keep total obligations under 50% of income |
| Shape the loan | Product picker, amount and tenure sliders, live EMI tile and key-facts line | `quoteEmi`, `quoteSummary` via `callAgentFunction`; one call in flight per function, the latest value queued |
| Guardrail | Review button disabled with the reason when the EMI doesn't fit | `@checks` with `checkAffordability`, a server-side function |
| Key Fact Statement | Amount, rate, APR including fee, net disbursal, EMI, total interest, total payable, cooling-off | Re-computed on the server from the chosen terms |
| Consent | "I have read the KFS" and "I agree to a bureau check", ticked by the customer | Submit has `@checks` on both; the server checks again |
| Received | Reference and next steps | Demo only |

## Architecture

```mermaid
sequenceDiagram
    participant C as Customer
    participant R as Browser (A2UI renderer)
    participant A as Agent
    participant L as lending.py
    C->>R: "5 lakh for a wedding, I earn 1.2L, 15k EMI"
    R->>A: message
    A->>L: products, eligibility at 36 months
    A-->>R: createSurface (sliders, tiles bound to agent functions)
    R->>A: callAgentFunction quoteEmi(pl_standard, 500000, 36)
    A->>L: quote
    A-->>R: agentFunctionResponse "₹16,429 / month"
    C->>R: drags amount to 7 lakh
    R->>A: callAgentFunction quoteEmi(..., 700000, ...)
    A-->>R: agentFunctionResponse
    C->>R: Review key facts (enabled only if checkAffordability is valid)
    R->>A: action review {loan}
    A->>L: re-quote and re-check
    A-->>R: Key Fact Statement surface
```

**Why agent functions instead of sending all the maths to the browser?** Credit rules and pricing are the bank's IP and change often. With agent functions the browser stays a thin renderer, the rule runs in one place, and every quote is logged on the server. The cost is a round trip per change, which the renderer limits to one in-flight call per function.

## Run it

```bash
cd generative_ui_agents/loan_offer_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8104
```

Open http://localhost:8104, click an example, then drag the sliders and watch `callAgentFunction` / `agentFunctionResponse` pairs in the protocol inspector.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

6 tests: EMI and APR maths, intake rules (lakh, k, LPA, existing-customer flags), the full flow including real `callAgentFunction` round trips over HTTP and an unknown-function error, the missing-income form, profile updates from a follow-up message, and LLM bounds and fallback. The renderer test in `../a2ui_kit/web/tests` checks that the renderer routes the three functions, shows "Checking…" while waiting, keeps the last value, and queues slider changes.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Offer-to-application conversion | The funnel step this fixes | +20% vs a static calculator |
| Share of applications that pass credit on first try | Fewer declines because the UI shows only what fits | Up, with no rise in later defaults |
| Slider interactions before review | Engagement; too many may mean confusion | 3 to 10 |
| KFS dwell time | Customers actually read the terms | Over 20 seconds median |
| Complaints about undisclosed charges | Compliance | Zero |

**Risks**

| Risk | Mitigation |
|---|---|
| Model misreads income (annual vs monthly) | Profile line shows what was understood; customer can correct it in chat; eval set covers LPA, lakh and k |
| Showing an offer the bank won't honour | Quote, eligibility and KFS all come from one server function; final credit decision is still underwriting's |
| Mis-selling: nudging to the biggest loan | Default amount is what they asked for, capped at what fits; the cap is shown, not pre-selected |
| Agent ticks consent for the customer | Consent boxes are the customer's; submit needs both and the server checks |
| Chatty network | One in-flight call per function; production would add caching and debouncing |

**Eval ideas**

- 200 customer messages with gold profiles: field accuracy for income, EMIs, amount and tenure, with tricky units ("1.2L", "18 LPA", "95k take-home").
- Property tests on `lending.py`: APR is never below the headline rate when there's a fee; max amount always yields an EMI within capacity.
- Usability test: can customers explain the total cost after reading the KFS?

**What I'd build next:** bureau-score based pricing, a co-applicant flow, and the same surface rendered in a mobile app with the official Flutter renderer to show one agent driving two front ends.

## Files

| File | Role |
|---|---|
| `lending.py` | Products, EMI, APR, eligibility, quotes |
| `intake.py` | Rule and LLM extraction of the customer's stated numbers |
| `agent.py` | Surfaces, actions and the three agent functions |
| `../a2ui_kit/catalogs/lending_v1.catalog.json` | Declares the agent functions so renderers route them and validators accept them |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
