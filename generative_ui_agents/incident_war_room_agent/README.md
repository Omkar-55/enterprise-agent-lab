# Incident war room agent (A2UI)

An on-call assistant that turns a burst of alerts into one live incident screen. It groups alerts that belong together, names the likely cause with its evidence, sets severity from a fixed matrix, runs the read-only runbook checks itself, and keeps the war room up to date as new signals arrive. People do the risky parts: the rollback needs a typed confirmation, the status page update needs a press of Publish, and the incident closes only once the fix is verified. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`.

> Demo only. The services, alerts, deploy, clock and rollback are simulated. Nothing touches a real system and nothing is published.

![The war room right after declaring the payments incident](docs/screenshot.png)

*The war room right after declaring the payments incident. Captured from the running app in mock mode, without a model.*

**See it in use:** Show alerts, declare the incident, type the confirmation and run the rollback, advance the clock, and redraft the status page.

![Show alerts, declare the incident, type the confirmation and run the rollback, advance the clock, and redraft the status page](docs/demo.gif)

## The problem

In the first fifteen minutes of an outage, on-call engineers spend more time assembling context than fixing anything: twenty alerts across five services, a deploy log in another tab, a runbook in a wiki, a status page someone has to remember to update, and a timeline nobody writes down until the postmortem. Severity gets argued, customer updates promise times nobody can keep, and the postmortem is reconstructed from chat scroll.

**Users:** on-call engineers and incident commanders (primary), comms or support leads who own the status page, and engineering managers who read postmortems.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Triage | Alerts grouped into likely incidents, each with suspect service, evidence, severity and its alerts | One `List` **template**, a `DataTable` inside each card |
| Declare | SEV1 or SEV2 opens a war room; SEV3 raises a ticket for the owning team instead | Server-side policy, not a button that's hidden |
| War room | Tabs for overview (live KPIs), runbook, timeline, status page and resolve | `Tabs`, `KpiTile`, `DataTable`, `StatusBadge` |
| Runbook | The agent ticks the read-only checks with what it found; people do the rest | Agent findings written into the data model |
| Rollback | Button stays disabled until you type `ROLLBACK payments-gateway` exactly | `@checks` with a `regex` rule in the browser, the same check on the server |
| Advance clock | New alerts, cleared alerts, severity changes and verification arrive in place | `updateDataModel` to the triage view **and** the war room |
| Status page | Draft per stage; Identified, Monitoring and Resolved are each gated on facts | Model writes one impact sentence; code writes the rest |
| Resolve | Needs error rate below 1% for 5 minutes and a postmortem owner | War room is deleted; a postmortem draft surface replaces it |

**The scenario:** at 14:03 `payments-gateway` v2.14 ships a retry policy change. From 14:05 card payments fail, then checkout and the app fail with them. A search latency blip at 14:08 and a stock sync lag at 14:20 are unrelated and must stay out of the incident. If nobody rolls back, the payment error rate crosses 10% at about 14:15, and the incident becomes SEV1 the next time the clock moves.

## How the logic works

| Part | Rule (`incidents.py`, `comms.py`) |
|---|---|
| Grouping | An alert joins a group if its service calls, or is called by, the group's first service (directly or not) and it fired within 10 minutes of an alert in the group |
| Suspect | The service the others depend on; a deploy to a group service up to 30 minutes before the first alert overrides it, and becomes evidence |
| Severity | SEV1: payments failing at 10% or more. SEV2: payments failing. SEV3: other customer-facing degradation, or internal. SEV4: all cleared |
| War room | SEV1 and SEV2 only; lower severities go to the owning team's queue |
| Rollback | Needs the typed confirmation **and** the deploy check done, runs once |
| Status page stages | Identified only after the cause is confirmed; Monitoring only after the fix; Resolved only after resolution |
| Status page text | The impact sentence (model or rules) is dropped if it has a number, a time promise, a cause, or compensation words. Human edits are checked for time promises and compensation before publishing |
| Resolve | Error rate below 1% for 5 minutes (checked by the agent from metrics) and a named postmortem owner |
| Postmortem | Time to declare, time to mitigate, duration, peak error rate, the timeline, and action items built from what happened |

## Architecture

```mermaid
flowchart LR
    S[Simulated alerts,<br/>metrics, deploys] --> C[correlate + severity<br/>incidents.py]
    C --> T[Triage surface<br/>List template]
    T -->|Declare| P{SEV1/2?}
    P -->|no| Q[Ticket to owning team]
    P -->|yes| W[War room surface<br/>tabs]
    W -->|read-only checks| R[Agent ticks runbook]
    W -->|typed confirm| B[Rollback<br/>server re-checks]
    W -->|stage + draft| M{Impact sentence}
    M -->|mock| RU[Rules]
    M -->|LLM| L[OpenRouter / DeepSeek / others] --> F[Filter: no numbers,<br/>times, causes, promises]
    S -->|Advance clock| U[updateDataModel<br/>triage + war room]
    W -->|verified + owner| PM[Postmortem draft surface]
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| Which alerts belong together, likely cause, severity | Code | On-call shouldn't argue about it mid-outage, and it has to be the same every time |
| Read-only checks (dashboard, last deploy, verification) | Agent | Safe to automate, and it saves the first ten minutes |
| Rollback, calling the provider, publishing updates, closing | People | Changes production or speaks to customers |
| The customer-impact sentence | Model, filtered | Plain language helps; promises and guesses don't |

## Run it

```bash
cd generative_ui_agents/incident_war_room_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8108
```

Open http://localhost:8108 and click **Show alerts**. Try declaring the search group first (it gets a ticket, not a war room), then declare the payments group. In the war room, try to publish an **Identified** update and edit in "fixed within the hour" to see it refused. Type the confirmation, run the rollback, publish, then press **Advance 5 minutes** three times and resolve. To see escalation, declare and advance without rolling back.

Without a key everything runs on rules. With a key, only the status page impact sentence comes from the model, and the rule sentence replaces it if the model's fails the filter or the call fails.

### Scenario eval

```bash
python eval_scenarios.py
```

`eval/scenarios.json` holds 12 labelled alert streams on a nine-service map (checkout, payments, orders database, login, CDN, notifications and more), each with the groups and suspect an experienced on-call engineer would pick. They cover a database slowdown with no deploy, a deploy to a caller while its dependency fails, a deploy too old to blame, two unrelated problems in the same minute, the same services 25 minutes apart, and a caller that alerts before its dependency.

`eval/heldout.json` holds 6 more, written after the last change to the grouping rules (committed together with it, so the history can't show the order) and never used to tune them: login, notifications and CDN failures, a deploy 40 minutes before, and an unrelated slowdown alongside a real incident.

| Set | Scenarios passing |
|---|---|
| Development (12) | 12 of 12 |
| Held out (6) | 6 of 6 |

The first version passed 11 of 12. The miss was S11: when two dependencies of one caller fail within minutes (orders database, then payments, then checkout), it opened two groups where an engineer sees one incident. The fix merges a group into another when a caller in the other group started failing at or after it did; a caller that failed *before* a dependency (the app, then search) stays apart, so S01 and S04 still hold. When two dependencies fail together, the evidence also says to look for a shared cause. A held-out set this small mostly catches regressions; real alert history is the next test. No model is involved in grouping, so these numbers don't change with a key.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

9 tests: grouping keeps unrelated alerts apart and finds the deploy, severity escalates without a fix and recovers after rollback, SEV3 goes to a ticket, the full flow from declare to postmortem, escalation shows in the timeline without unrelated alerts, status page stage gates and the promise check on edited text, the impact filter, the LLM paths with a scripted model, and the scenario eval (development and held-out sets) with the caller-deploy edge case.

**Not tested:** none of this has run against a live model yet, so the model's impact sentences, and how often the filter has to replace them, are unmeasured. It has never been connected to a real alerting, metrics or deploy system.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Time from first alert to declared incident | Detection and triage speed | −50% vs today |
| Time to mitigate (first alert to fix in place) | The number customers feel | −30% |
| Alert groups that were split or merged wrongly | Grouping quality | Under 5%; review every miss |
| Status updates published on time, and corrected later | Comms quality | 95% on time; near-zero corrections |
| Postmortems started within 24 hours | Learning loop | 90%+, because the draft already exists |
| On-call satisfaction after incidents | Adoption | Ask after every SEV1/SEV2 |

**Risks**

| Risk | Mitigation |
|---|---|
| Wrong suspect sends on-call down the wrong path | Evidence is shown, not just the verdict; humans still run every change |
| Rollback pressed in a panic | Typed confirmation in the browser and on the server; only runs once; deploy check must be done first |
| Status page over-promises | Code owns status and timing; model sentence filtered; human edits checked for time promises |
| Unrelated alerts pollute the incident | Grouping by dependency and time; unrelated alerts stay out of the timeline |
| Automation hides judgement | The agent only does read-only steps and says what it found |
| Stale war room after resolution | It's deleted and replaced with the postmortem; old actions are refused |

**Eval ideas**

- Replay six months of real alert streams with incident labels; measure grouping precision and recall, and how often the deploy suspect was right.
- A golden set of status page situations; count model sentences that the filter rejects, and have comms leads rate the ones it keeps.
- Game days: run the war room on staged failures and time each step against the old process.
- Postmortem drafts vs the final postmortems: which action items survived review.

**What I'd build next:** real connectors (alerting, metrics, deploy history, the status page tool) behind the same functions, paging people into roles from the war room, and Slack incident channels that render the same A2UI surface.

## Files

| File | Role |
|---|---|
| `incidents.py` | Simulated services, alerts, deploys and metrics; grouping, suspect, severity, runbook checks, resolve rules |
| `comms.py` | Status page drafts, the impact-sentence filter, rule and LLM impact sentences |
| `agent.py` | Triage, war room, rollback, status page, clock, resolve and postmortem surfaces |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
