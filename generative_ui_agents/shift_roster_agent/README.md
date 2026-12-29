# Shift roster agent (A2UI)

A weekly roster for a dark store (a small, delivery-only warehouse) that a store manager can change by talking. The agent turns the order forecast into how many leads, pickers and packers each shift needs, builds a roster that never breaks labour rules, and shows coverage, cost and every issue on one screen. When the manager says *"Ravi can't work Friday"*, it repairs the roster with as few moves as possible and updates the same screen in place, listing exactly what moved. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`.

> Demo only. The store, staff and forecast are invented, the rules are simplified, and publishing sends nothing.

![Next week's roster with coverage, cost, open slots and rule issues](docs/screenshot.png)

*Next week's roster with coverage, cost, open slots and rule issues. Captured from the running app in mock mode, without a model.*

## The problem

Store and warehouse managers rebuild rosters every week in spreadsheets, then patch them all week as people call in sick. Each patch risks a rule break nobody notices (someone closing at 23:00 and opening at 07:00, a seventh day in a row, hours over contract) and shifts that end up short at the busiest times. Scheduling tools exist, but most are form-heavy, so the last-minute changes still happen over chat and never reach the tool.

**Users:** store and shift managers (primary), staff who receive the roster, and regional ops or HR checking labour compliance and cost.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Build | KPIs (coverage, labour cost, open slots, rule issues) and four tabs | `KpiTile`, `Tabs` |
| Week | Each person's shift and role per day, ✗ for unavailable, hours against contract | `DataTable` |
| Coverage | Each shift's forecast orders, leads, pickers and packers scheduled vs needed | `DataTable` |
| Issues | Open slots, labour-law breaks (none, by construction) and contract or preference exceptions | `DataTable` |
| Change in words | "Sana is sick on Wednesday and Thursday" → repaired roster and a list of moves | `updateDataModel` on the same surface |
| Edit | Person, day, shift, role, reason. Law breaks are refused; contract or preference exceptions need a reason | `ChoicePicker` chips, `@checks`, server checks |
| Publish | Blocked while any slot is open unless the manager ticks that they'll arrange cover | `CheckBox` the person ticks; server re-checks |

## The rules

| Rule | Kind | Detail |
|---|---|---|
| Staffing | Coverage | One shift lead per shift, one picker per 90 forecast orders, one packer per 150 |
| Weekly hours | **Law** (blocks) | No more than 48 hours a week |
| Rest | **Law** (blocks) | At least 11 hours between shifts, so evening (to 23:00) then next morning (from 07:00) is out |
| Day off | **Law** (blocks) | At least one day off a week; one shift a day |
| Availability and skills | **Law** (blocks) | Nobody on a day they're unavailable or in a role they're not trained for |
| Contract hours | Soft | Going over someone's contract needs a reason |
| Preferences | Soft | Someone who prefers mornings can be put on an evening only with a reason, or if they said yes |

**How the roster is built** (`roster.py`): slots are filled from Monday morning to Sunday evening. For each slot it picks someone whose main role it is, who already works that shift type (so nobody flips from a late to an early), with the fewest hours so far and then the lowest rate. It tries first without bending any soft rule, then with, and leaves a slot open rather than break a law rule. A last pass tries one swap per open slot (move someone across shifts on that day and backfill them). A change in words removes the affected shifts and refills only those, so the rest of the roster stays as staff already know it.

With the demo data, two slots are genuinely open (Saturday evening picker, Sunday evening packer): everyone who could fill them is already working that day, would break the rest rule, or is at the 48-hour limit. The screen says so instead of hiding it. *"Vikram can work Sunday"* closes one.

## Architecture

```mermaid
flowchart LR
    F[Order forecast] --> N[Staff needed per shift]
    S[(Staff: roles, contracts,<br/>availability, preferences)] --> SO
    N --> SO[Solver: fill, then one-swap repair<br/>law rules never broken]
    SO --> U[Roster surface<br/>KPIs + tabs]
    M[Manager message] --> I{Read change}
    I -->|mock| R[Rules]
    I -->|LLM| L[OpenRouter / DeepSeek / others] --> V[Check name and days<br/>against the staff list]
    R & V --> RP[Remove affected shifts,<br/>refill only those]
    RP -->|updateDataModel + diff| U
    U -->|Edit / Publish| C[Server checks:<br/>law refuses, soft needs a reason,<br/>gaps need the manager's tick]
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| What the manager's message means | Model (or rules), checked against the staff list | Free text is the model's job; a wrong name must not move anyone |
| Who works when | Solver | Rules have to hold every time, and the result should be the same on a rerun |
| Exceptions to contracts and preferences | The manager, with a reason | It's a judgement about people, and it should be on record |
| Publishing with open slots | The manager, by ticking the box | Someone has to own finding cover |

## Run it

```bash
cd generative_ui_agents/shift_roster_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8110
```

Open http://localhost:8110 and click **Build the roster**. Then try **Ravi can't work Friday** and **Sana sick Wed and Thu** and watch the Week tab and the reply list the moves. On **Edit**, put Deepak on Tuesday morning (refused: he closes Monday night), then put John on Sunday evening (needs a reason, because he's over his contract and prefers mornings). Publish without ticking the box, then with it.

Without a key, changes are read with rules. With a key, the model reads them and anything that isn't a real staff name or a day of the week is dropped.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

8 tests: the solver never breaks a law rule and puts a lead on every shift with at most 5% of slots open, the rest and weekly-hours rules, the rule reader, a change in words that repairs instead of rebuilding and updates the surface in place, availability closing a gap, manual edits (law refused, soft needs a reason) and the publish gate, the model reader ignoring unknown names and days, and fallback when the model fails.

**Not tested:** this hasn't run against a live model yet, so how well the model reads real manager messages ("swap Ravi and Imran on Fri") is unmeasured. The solver is a greedy fill with one-swap repair, not an optimiser, and it has only been tried on this 14-person store.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Manager time spent on the roster per week | Core value | −60% |
| Rule breaks found after publishing | Compliance | Zero |
| Shifts short at the busiest hours | Service level | −50% vs the spreadsheet roster |
| Shifts moved per change | Stability for staff | Usually 1–3 |
| Overtime and over-contract hours | Cost and fairness | Down, and every one has a reason |
| Changes made by message vs by form | Adoption | Most changes by message |

**Risks**

| Risk | Mitigation |
|---|---|
| A misread message moves the wrong person | Names and days checked against the staff list; the reply lists every move |
| The roster churns after each change | Only the affected shifts are refilled |
| Rules differ by state or contract | Rules are code, in one place, with tests; real use needs each state's rules |
| Quiet bias in who gets weekends or late shifts | Hours and shift types are visible per person; fairness checks are an easy next step |
| Publishing with holes | Gaps are counted and the manager has to tick that they'll arrange cover |
| Staff data in prompts | Only the manager's message and first names go to the model |

**Eval ideas**

- 300 real manager messages labelled with person, days, shift and can/can't; accuracy for rules vs model, including swaps and partial days.
- Compare the solver's coverage and cost against last quarter's actual rosters on the same forecasts.
- Fairness report: weekends and evenings per person over a month.
- Ask managers to rate the move lists: are they the moves they would have made?

**What I'd build next:** shift swaps requested by staff and approved by the manager, a fairness score, labour rules per state, and the roster sent to each person's phone with an accept button.

## Files

| File | Role |
|---|---|
| `roster.py` | Forecast, staff, staffing needs, rule checks, solver with one-swap repair, cost, diff |
| `intake.py` | Rule and model readers for availability changes, checked against the staff list |
| `agent.py` | Roster surface with tabs, changes in words, manual edits, publish gate |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
