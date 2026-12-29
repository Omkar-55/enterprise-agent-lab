# Travel request agent (A2UI)

A corporate travel request that checks itself against policy before it reaches anyone. An employee says where, when and why; the agent shows outbound, return and hotel options, marks each one in policy, needs a reason, or blocked, with the rule that decided it, adds up the trip, and works out who approves. One written reason covers every exception, and the server refuses to submit anything blocked or unexplained. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`.

> Demo only. The company, employees, fares, hotels and policy are invented. Nothing is booked, charged or sent.

![Trip to Mumbai with a pricier morning flight chosen and flagged as needing a reason](docs/screenshot.png)

*Trip to Mumbai with a pricier morning flight chosen and flagged as needing a reason. Captured from the running app in mock mode, without a model.*

## The problem

Travel policy lives in a PDF nobody reads. Employees book what suits them, the request bounces back from the manager or the travel desk two days later ("why not the 06:10?", "this hotel is over cap"), and fares go up while it bounces. Managers approve exceptions without seeing which rule was broken. Finance finds the leakage at month end.

**Users:** employees who travel (primary), their managers, the travel desk, and finance.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Ask | "Mumbai 12-14 Jan for a client workshop, morning flights", or for a colleague ("London for Meera...") | Message, read by rules or a model |
| Trip header | Estimated total, policy status, number of approvers, the cabin your grade allows on this route | `KpiTile`s |
| Outbound, Return, Hotel | One card per option with time, carrier, stops, cabin, fare, refundability and the policy verdict | `List` **template**; each Choose button sends its own option id |
| Choose | Totals, policy status, headline and approvers update in place; a blocked option is refused by the server | `updateDataModel` |
| Review and submit | Every policy line, the cost breakdown, purpose, one reason for any exception, and the approval chain | `DataTable`s, `TextField`s |
| Submit | Request id and who it goes to; after that the options are locked | Server re-checks everything |

## The policy (`policy.py`)

| Rule | Detail |
|---|---|
| Cabin | Economy by default; premium economy for managers (L4-L5) on flights over 9 hours; business for directors (L6+) on flights over 6 hours. A higher cabin is blocked |
| Lowest logical fare | A fare may be up to 15% above the cheapest nonstop in the same cabin within 3 hours of the chosen departure. More than that needs a reason |
| Hotel cap | Nightly cap by city and band (for example Mumbai: ₹9,000 staff, ₹12,000 manager, ₹18,000 director). Over the cap needs a reason; over 1.5 times the cap is blocked |
| Notice | 7 days ahead for domestic, 14 for international. Less needs a reason (it isn't blocked: some trips are urgent) |
| Approvals | Manager always, and the manager sees each exception with its reason. Travel desk for international (visa, insurance, forex). Department head when the total is over ₹1,50,000 |
| Per diem | By city, for each day of the trip |

For the Mumbai example, the 08:45 Vistair is ₹1,230 above the 06:10 IndiSky, so it needs a reason; the Marine Palace at ₹24,500 a night is blocked against a ₹9,000 cap; Harbour Inn BKC is in policy.

## Architecture

```mermaid
flowchart LR
    M[Employee's message] --> I{Read where, when, why}
    I -->|mock| R[Rules]
    I -->|LLM| L[OpenRouter / DeepSeek / others] --> G[City from the policy,<br/>dates written in the message,<br/>traveller from the directory]
    R & G --> P[policy.py<br/>options, verdicts, totals, approvers]
    P --> U[Trip surface<br/>options, review, approval chain]
    U -->|Choose| C[Server re-checks the option<br/>refuses blocked ones]
    U -->|Submit| S[Server re-checks everything<br/>refuses blocked or unexplained]
    C --> U
    S --> U
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| Where, when, why, for whom | Model (or rules), checked | The city must be in the policy and in the message; the dates must be written; the traveller must be in the directory |
| In policy, needs a reason, blocked | `policy.py` | The same answer for everyone, with the rule shown |
| Which option to take | The traveller | They know the meeting time and the client |
| Whether an exception is fine | The manager | They see the rule, the gap and the reason together |
| Booking | The travel desk, after approval | Out of scope here; nothing is booked |

## Run it

```bash
cd generative_ui_agents/travel_request_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8117
```

Open http://localhost:8117 and click **Mumbai, 12-14 Jan**. Choose the 08:45 outbound (flagged), any return, and try **The Marine Palace** (refused). Choose Harbour Inn BKC, open **Review and submit** and press **Submit for approval**: it asks for a reason. Add one and submit again. Then try **London, director, short notice** to see business class allowed, the notice exception and the travel desk added to the approvers.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

8 tests: cabin by grade and flight length, lowest logical fare, hotel caps and the block above 1.5 times, booking notice, approvers (travel desk and department head added only when needed), the rule reader, the model reader dropping a city, traveller and purpose that aren't in the message, fallback when the model fails, the full flow (exception, refused submit, reason, submit, locked), blocked and never-offered options refused, and stale screens refused.

**Not tested:** this hasn't run against a live model yet. Fares and hotels are generated from a small table; a real build would call the travel management company's search and read the policy from its configuration.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Requests sent back by the manager or travel desk | The bounce is the real cost | Down by half |
| Share of trips in policy at first submit | Policy understood at the point of choice | Up |
| Average fare paid against the lowest logical fare | Leakage | Gap shrinks |
| Days from request to approval | Fares rise while it waits | Down |

**Risks**

| Risk | Mitigation |
|---|---|
| A reason written to pass, not to explain | The manager sees the reason next to the exact rule and the rupee gap, and finance can sample them |
| The model books for the wrong person | The traveller must be in the directory and named in the message; the header shows who |
| Policy drift between this tool and the PDF | One policy module, versioned; a real build would load it from the travel tool's configuration |
| Fares change between submit and booking | Out of scope; the travel desk re-prices at booking and the request shows it was an estimate |

**Eval ideas**

- 100 real trip requests labelled with city, dates and traveller; accuracy of the reader with and without a model.
- Replay last quarter's approved trips through the policy: how many exceptions went through without a reason?
- A/B the review screen: does showing the rupee gap change which flight people choose?

**What I'd build next:** live fares from the travel management company, a "cheapest in policy" shortcut, trip changes after approval with a re-check, and expense pre-fill from the approved request.

## Files

| File | Role |
|---|---|
| `policy.py` | Employees, cities, caps, fares and hotels, the policy checks, totals and approvers |
| `intake.py` | Rule and model readers for the trip request |
| `agent.py` | Trip surface with option lists, review, approvals and submit |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
