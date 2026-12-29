# Field service dispatch agent (A2UI)

A dispatch board for a building-maintenance team (lifts, HVAC, electrical, fire safety). The agent plans the day's jobs across technicians by skill, shift, travel between zones and parts in the van, then re-plans in place when the day goes wrong: a technician calls in sick, or a P0 comes in at 10:15 because someone is stuck in a lift. Stops already started stay put. The dispatcher can override any job and sees what it costs. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`.

> Demo only. The company, customers, technicians and travel times are invented. Nothing is sent to anyone.

![Dispatch board at 10:15 after a lift entrapment came in and the dispatcher moved it to a technician who arrives too late](docs/screenshot.png)

*Dispatch board at 10:15 after a lift entrapment came in and the dispatcher moved it to a technician who arrives too late. Captured from the running app in mock mode, without a model.*

## The problem

Dispatchers plan the morning on a whiteboard or a spreadsheet, and it holds until about 9:30. Then someone calls in sick, a hospital loses power, or a lift traps two people, and the dispatcher re-plans in their head while on the phone. Gold-contract SLAs get missed because nobody noticed that moving one technician pushed another job past its deadline, and technicians get their new stops by phone, one at a time.

**Users:** dispatchers (primary), field technicians, and the service manager who answers for SLAs.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| "Plan today" | Jobs, at risk and missed, unassigned, technicians on shift, total drive time | `KpiTile`s |
| Jobs | One card per job: customer, zone, priority, contract tier, who arrives when against the SLA, and a status badge; open jobs first | `List` **template**; each card's buttons send its own job id |
| Technicians | Each technician's stops in order, with drive time, depot stops and what's started | `List` of Markdown cards |
| "Ravi is off sick" | Re-plan from now; the Changes tab says what moved for whom | `updateDataModel` |
| "New P0 at 10:15: lift stuck at Prestige Tower, Hebbal" | The clock moves to 10:15, started stops stay, the P0 goes to the nearest qualified technician | Same surface updates |
| Next technician / Let the planner choose | The dispatcher locks a job to someone else; the server checks skill and shift, re-plans, and says the drive-time cost and any SLA it breaks | Server checks |
| Messages | One schedule per technician from now on, drafted | Nothing is sent |

## How the plan works (`dispatch.py`)

| Part | Rule |
|---|---|
| SLAs | P0 (someone trapped or at risk) 1 hour, P1 4 hours, P2 8 hours, P3 next day, from when the job was opened |
| Order | Jobs by SLA deadline, Gold contracts first on a tie |
| Choice | Each job goes to the qualified technician on shift who arrives soonest without going past their shift end; being late is avoided before arriving early |
| Parts | If the van doesn't carry the part, the route goes via the depot (20 minutes there) |
| Started stops | A re-plan keeps every stop a technician has already reached and carries on from where it ends |
| Locked jobs | A job the dispatcher moved goes to that technician or, if it can't fit, stays unassigned with the reason, rather than the planner quietly moving it back |
| At risk | Less than a quarter of the SLA (at most 45 minutes) left at arrival |

For the example: Ravi off at 08:00 moves four jobs, all still on time. The 10:15 entrapment goes to Farah (already in Hebbal), arriving 10:40 against an 11:15 SLA. Moving it to Joseph adds 45 minutes of driving and misses the SLA, and the board says so.

## Architecture

```mermaid
flowchart LR
    M[Dispatcher's message] --> I{Plan, off, back,<br/>new job, schedules}
    I -->|mock| R[Rules]
    I -->|LLM| L[OpenRouter / DeepSeek / others] --> G[Technician on the roster,<br/>zone we serve,<br/>customer written in the message]
    R & G --> P[dispatch.py<br/>plan, re-plan from now,<br/>keep started stops]
    P --> U[Board surface<br/>jobs, technicians, changes, messages]
    U -->|Next technician / Let the planner choose| C[Server checks skill and shift,<br/>re-plans, reports the cost]
    C --> U
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| What happened (who's off, what the new job is) | Model (or rules), checked | Names must be on the roster, zones served, the customer written in the message |
| Who goes where, in what order | `dispatch.py` | Skills, shifts, travel and SLAs, the same every time |
| Overrides | The dispatcher | They know things the plan doesn't (a customer who asked for someone, a van that's low on fuel) |
| Telling technicians | The dispatcher | The schedules are drafts; nothing is sent |

## Run it

```bash
cd generative_ui_agents/field_service_dispatch_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8118
```

Open http://localhost:8118 and click **Plan today**, then **Ravi is off sick** and open the Changes tab. Click **P0: lift stuck, 10:15**, then **Next technician** on the P0 card to see the SLA break, and **Let the planner choose** to undo it. Finish with **Draft the schedules** on the Messages tab.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

8 tests: the plan respects skills, shifts, one job at a time and depot stops for missing parts; a re-plan keeps started stops and reports what moved; a locked job that can't fit stays unassigned; the rule reader for all message kinds; the model reader dropping an invented customer and a technician who isn't on the roster, plus fallback when the model fails; the full flow (sick, P0, override that misses the SLA, undo, started job refused); an event before any plan builds the board first; drafted schedules; and stale boards refused.

**Not tested:** this hasn't run against a live model yet. Travel times are a fixed table for mid-morning; a real build would use a routing service with live traffic and the job list from the service desk.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| SLA attainment on P0 and P1 jobs | What the contract pays for | 98%+ |
| Minutes from a disruption to a published new plan | The whiteboard's weak spot | Under 5 |
| Drive time per job | Cost and technician fatigue | Down |
| Overrides that broke an SLA | Whether the cost warning works | Down over time |

**Risks**

| Risk | Mitigation |
|---|---|
| The plan sends someone unqualified to a lift entrapment | Skill is a hard rule in code, and overrides are checked the same way |
| Re-plans move people mid-job | Started stops are fixed; only what hasn't started moves |
| Too many changes confuse technicians | The Changes tab lists them; a real build would limit how often one person's route changes |
| A wrong reading of the message (wrong person off) | The board header and the reply name the person and the change before any schedule goes out |

**Eval ideas**

- Replay a month of real days with their disruptions: SLA attainment and drive time against what the dispatchers did.
- 200 dispatcher messages labelled with kind, technician, customer and zone; reader accuracy with and without a model.
- Count how often dispatchers override and why; the most common reason is the next rule to add.

**What I'd build next:** live locations from the technicians' phones, jobs that can be split across days, breaks and overtime rules, and schedules pushed to the technician app with an acknowledgement.

## Files

| File | Role |
|---|---|
| `dispatch.py` | Technicians, jobs, travel table, the planner, re-plan from now, SLA status, changes |
| `intake.py` | Rule and model readers for the dispatcher's messages |
| `agent.py` | Board surface with job cards, technician routes, changes and drafted schedules |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
