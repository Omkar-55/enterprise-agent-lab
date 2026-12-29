# Onboarding plan agent (A2UI)

A new-hire onboarding planner that works across teams. A manager says who's joining, as what, where and when; the agent builds every team's tasks from the role's template (HR, IT, facilities, the manager and a buddy), works each one back from day 1 in working days, and flags the ones that can no longer finish in time, with the fallback for each. Teams tick tasks off on the same screen, prerequisites are enforced, and moving the start date re-plans everything in place. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`.

> Demo only. The company, task templates and new hire are invented. Nothing is ordered, created or sent.

![Onboarding plan for a software engineer starting 6 Jan, with two tasks already late](docs/screenshot.png)

*Onboarding plan for a software engineer starting 6 Jan, with two tasks already late. Captured from the running app in mock mode, without a model.*

## The problem

A new hire's first day depends on five teams who don't share a tool: HR runs background checks, IT orders and images a laptop and creates accounts, facilities prints a badge, the manager sets up a buddy and goals. Each has its own lead time and some depend on others (no system access before the background check clears). When a start date is close, nobody notices that the laptop needed ordering last week until day 1, and the new hire spends their first morning in reception.

**Users:** hiring managers (primary), HR and IT onboarding coordinators, facilities, and the new hire's buddy.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Plan | Start date, open tasks, tasks already late, and the earliest start with nothing late | `KpiTile` |
| Tasks | One card per task: owner team, start-by and due dates, what it waits on, the fallback if it's late | `List` **template**; each card's buttons send its own task id |
| Mark done / Use fallback | Prerequisites enforced; a fallback only for a task that's late and has one | Server checks; `updateDataModel` |
| By team, Day 1 | Open and late counts per team; what's still open and due by day 1 | `DataTable`s |
| Start date | Date picker or "move the start to 13 Jan"; done tasks stay done | `DateTimeInput`; same surface updates |
| Welcome note | A draft for the manager to edit and send | `TextField`; nothing is sent |

## How the plan works (`onboarding.py`)

| Part | Rule |
|---|---|
| Templates | Engineer, sales executive and store manager; each adds its own tasks (code access, CRM licence, store systems and safety training) |
| Dates | Each task has a deadline relative to day 1 and a lead time in working days; weekends and company holidays are skipped |
| Prerequisites | A task's prerequisites must be due before it can start, so their deadlines move earlier as needed |
| Late | A task is late if its latest start date has passed and it isn't done or covered by a fallback |
| Fallbacks | Background check: start on conditional access with no customer data. Laptop: a loaner. Badge: visitor pass with escort |
| Earliest safe start | The first working day from which nothing would be late |

For the example (an engineer starting Wed 6 Jan, planned on Tue 29 Dec), the background check and laptop should have started on 24 Dec. The plan offers their fallbacks, or a start of Mon 11 Jan with nothing late.

## Architecture

```mermaid
flowchart LR
    M[Manager's message] --> I{Read who, role, where, when}
    I -->|mock| R[Rules]
    I -->|LLM| L[OpenRouter / DeepSeek / others] --> G[Role from the templates,<br/>date written in the message]
    R & G --> T[Role template]
    T --> S[Schedule back from day 1<br/>working days, prerequisites]
    S --> U[Plan surface<br/>task cards, teams, day 1, welcome note]
    U -->|Mark done / Use fallback| C[Server checks prerequisites<br/>and lateness]
    U -->|Move start| S
    C --> U
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| Who's joining, as what, when | Model (or rules), checked | The start date must be in the message; the role must have a template |
| Dates, prerequisites, lateness | `onboarding.py` | Calendar maths and dependencies, the same every time |
| Using a fallback | The team that owns the task | It's a trade-off they own (a loaner laptop, conditional access) |
| Moving the start date | The manager | It changes the new hire's plans |
| Sending the welcome note | The manager | It's a message in their name |

## Run it

```bash
cd generative_ui_agents/onboarding_plan_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8115
```

Open http://localhost:8115 and click **Engineer, starts 6 Jan**. Press **Mark done** on "Role access granted" (refused: it waits on email and the background check), then **Use fallback** on the laptop. Then **Move to 13 Jan** and see the late tasks clear while done ones stay done.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

8 tests: working days around a holiday and weekend, scheduling with prerequisites and late tasks, the earliest safe start, role templates, the reader, marking done with prerequisites and fallbacks, moving the start (in words and with the picker) while keeping done tasks, the welcome draft, and the model reader needing the date in the message plus fallback when the model fails.

**Not tested:** this hasn't run against a live model yet. The templates, lead times and holidays are invented; a real team would load them from HR and IT systems.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| New hires with laptop, accounts and badge ready on day 1 | The point of onboarding | 95%+ |
| Tasks late at plan time, and how many were fixed by a fallback | Early warning | Track per team |
| Time to first meaningful work (first commit, first call) | Productivity | Down a few days |
| New-hire satisfaction at day 30 | Experience | Up |

**Risks**

| Risk | Mitigation |
|---|---|
| A task gets ticked without being done | Owners tick their own tasks; a real system would close tasks from the source (the laptop order, the badge print) |
| Access granted before the background check | It's a prerequisite; the fallback is explicitly "no customer data" |
| Wrong role template | The role must be one of the templates; the plan header shows it |
| New hire's personal data in prompts | Only the manager's sentence goes to the model |

**Eval ideas**

- Replay last quarter's joiners: how many day-1 failures would the late flags have caught in time?
- 100 manager messages labelled with role and date; accuracy of the reader.
- Survey new hires on day 1 readiness with and without the plan.

**What I'd build next:** tasks created in each team's own queue (IT tickets, HR system), automatic ticks from those systems, and the same plan for offboarding (access removal on the last day).

## Files

| File | Role |
|---|---|
| `onboarding.py` | Role templates, working-day calendar, scheduler, late tasks, earliest safe start |
| `intake.py` | Rule and model readers for the manager's message |
| `agent.py` | Plan surface with task cards, teams, day 1 list, start date, welcome note |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
