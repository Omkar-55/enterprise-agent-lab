# Roadmap planner agent (A2UI)

A product manager's quarterly planning screen. Twenty customer signals from support tickets, sales calls and interviews are grouped into fourteen backlog items, each scored with RICE and fitted to what each team can actually build this quarter. Pin what must ship ("we must ship SSO for the Northwind deal"), defer what can wait, or say what changed ("Mobile loses an engineer"), and the plan re-fits: the **Changes** tab says what came in, what got bumped, and the exact capacity reason. Approve, and the stakeholder update is ready to paste. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`.

> Demo only. The product, accounts, requests and numbers are invented. Nothing is sent to anyone.

![Q1 roadmap after pinning single sign-on: the Changes tab shows SSO added and ERP sync bumped because Platform has 1.8 weeks left](docs/screenshot.png)

*After pinning single sign-on: the parts sync with the ERP is bumped, with the reason. Captured from the running app in mock mode, without a model.*

![Plan, pin SSO from Not this quarter, lose a Mobile engineer, see the changes, approve, read the update draft](docs/demo.gif)

## The problem

Roadmap meetings argue about opinions because the evidence is spread across a support tool, the CRM and interview notes, and nobody can see what a "yes" costs. Someone says "we have to do SSO for the big deal", the room agrees, and two weeks later it turns out that pushed out the ERP sync three customers were promised. Capacity changes (someone leaves, a hire slips) rarely make it back into the plan at all.

**Users:** product managers and product leads (primary), engineering managers, and the sales and customer success leads who ask for things.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Plan next quarter | KPI tiles (items in plan, ARR of asking accounts covered, accounts served, capacity used), a capacity table per team, and tabs for the plan, what's out, changes, signals and the update draft | `createSurface` with `List` templates and a `DataTable` |
| Pin or Defer | One press on an item card; the plan re-fits and the open tab stays open | `action` with the item's id from the template (`context: {id: {path: "id"}}`), `updateDataModel` |
| Say what changed | "Mobile loses one engineer", "Web gains 2 engineers", "weigh revenue more", "defer the dashboard redesign" | Message, read by rules or a model, checked |
| Changes | What was added and bumped by each change, newest first, with the capacity or dependency reason | Data-bound `List` |
| Signals | The raw quotes behind each item, so a debate can go back to the evidence | Data-bound `List` |
| Approve | The update draft is final; further changes need Reopen; a pinned item that doesn't fit blocks approval | Server-side state |

## The rules (`roadmap.py`)

| Rule | Detail |
|---|---|
| Grouping | Raw signals are grouped by tag, so ten requests for offline count once, with ten pieces of evidence |
| Score | RICE: reach (accounts) × impact (0.5 to 3) × confidence (0.5 to 1) ÷ effort (engineer-weeks). "Weigh revenue more" multiplies by 1 plus the item's share of the largest ARR asking |
| Capacity | Engineers × 12 weeks × 70% focus (the rest is bugs, support and on-call) |
| Order | Pinned items first, then by score; an item comes in only if its team has room and its dependencies come too (their effort counts) |
| Deferred | A deferred item stays out, and so does anything that depends on it, with that reason |
| Approval | Blocked while a pinned item doesn't fit |

## Architecture

```mermaid
flowchart LR
    S[Support, sales, interviews] --> G[Group by tag] --> R[RICE score]
    R --> P[Fit to team capacity<br/>pins first, dependencies together]
    P --> U[Roadmap surface]
    U -->|Pin / Defer| P
    M[Change in words] --> I{Rules or model} --> K[Item named in the message,<br/>numbers written in it] --> P
    P --> D[Diff: added, bumped, why] --> U
    U -->|Approve| A[Update draft, final]
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| What customers asked for | The signals | Every item links back to its quotes |
| Score and fit | `roadmap.py` | The same answer every time, with the reason for every item left out |
| What must ship | The product lead | Strategy, deals and promises aren't in the score |
| What a sentence means | Model (or rules), checked | The item must be named in the message; engineer counts must be written |
| Sending the update | A person | It's a draft |

## Run it

```bash
cd generative_ui_agents/roadmap_planner_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8123
```

Open http://localhost:8123 and click **Plan next quarter**. Open **Not this quarter** and press **Pin** on Single sign-on, then click **Mobile loses an engineer** and open **Changes**. Try **Weigh revenue more**, defer Public API v2 to see the booking portal go with it, then **Approve plan** and read **Update draft**.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

6 tests: scores, capacity and dependencies, pins winning and diffs explaining what was bumped, a pinned item that can't fit, the change reader (pin, capacity up and down, defer, revenue, two items in one sentence), a model unable to pick an item or number the message doesn't name, and the full flow over HTTP (buttons, words, approve, locked, reopen) plus a blocked approval and stale screens.

**Not tested:** this hasn't run against a live model yet. Signals are a small canned set; a real build would pull them from the support tool, CRM notes and interview tags, with grouping done by a model and confirmed by a person.

## Eval

```bash
python eval_changes.py            # rules, no key needed
python eval_changes.py --model    # the model reader from your .env, with its checks
```

How well plain words are turned into a change to the plan: pins, defers, bringing items back, capacity up and down, and the scoring mode. The mistake that matters is a wrong change applied without anyone noticing (the wrong item pinned, a team's capacity cut by mistake); a sentence the reader can't make out, or one naming two items, goes back to the person, so it counts as "to a person".

| Set | Right | To a person | Wrong and unreviewed |
|---|---|---|---|
| Practice (16 cases) | 16 | 2 | 0 |
| Held out, frozen (12 cases, run once) | 5 | 6 | 2 |

"To a person" counts every change sent back, including one where asking was the right answer ("One web engineer is moving to the platform team" names two teams); that one is also among the 5 right. So of the 12: 5 right, 5 sent back that could have been applied, and 2 applied wrongly with nobody asked.

The practice set found five wordings the rules missed ("push offline mode out", "has to be in", "let's not do", "two people are leaving the mobile team", "is getting a new engineer"), now fixed. The held-out set shows the limit of keyword rules on this kind of language: most misses went back to the person, which is safe, but two were applied wrongly. "What happens if we drop everything except SLA alerts?" was read as deferring SLA alerts, and "**Keep** live technician location out of this quarter" was read as a pin. Both are left unfixed so the number stays honest. They're the case for running the model reader (which has to name the item from the message, and whose engineer counts must be written in it), and for the Changes tab, which lists every change so a wrong one is visible and can be reversed with the buttons on the plan.

### The shared check for words that flip the meaning

Every unreviewed miss above had the same shape: the reader found the right nouns and a verb, and missed a word that changed what was meant ("except", "what if", "don't", "will", a filter it doesn't know). [`a2ui_kit/guard.py`](../a2ui_kit/guard.py) now looks for those words before a reading is acted on, in front of both the rules and the model reader; when it finds one, nothing changes and the person is asked to say it as one plain instruction. The aim is fewer wrong changes with nobody asked, at the cost of a few more questions.

| Set | Without the check | With the check |
|---|---|---|
| Fresh round 1 (10 cases, written and pushed before the check existed) | 7 right, 3 wrong and unreviewed | 9 right, 0 |
| Fresh round 2 (8 cases, written after the check was written; pushed before the check was pushed or run; run once) | 5 right, 1 | 6 right, 0 |

Round 1 was written by the same author before the check, so it isn't blind: the check's words were chosen knowing the kinds of miss it holds. Round 2 is the honest number. On the frozen held-out set above, with the check: 6 of 12, 1 wrong and unreviewed ("keep ... out" is still read as a pin). What it costs and what it misses: "Photo proof of work can't slip again" is now asked about instead of pinned. Those are left as they are.

### Round 3: fixes from the earlier misses, then a new unseen set

On Dec 29 the reader was fixed from the misses above, all from sets that had already been run: more ways to say pin ("non-negotiable", "can't slip", "a hard requirement"), defer ("can wait", "keep ... out of this quarter", "shelve", "move to Q3"), restore ("back on the table") and unpin ("isn't a must anymore"), and capacity said as "Platform is down an engineer" or "hiring 2 more developers for Mobile". The phrases it now reads correctly are listed with the shared check, so "can't slip" isn't stopped as a negation.

A new set of 10 (`eval/fresh3.jsonl`) was written in the same step as the fixes, before the fixed rules were run on it, and then run once. It's committed together with the fixes, so the git history can't show that order; and it was written by the same author who wrote the fixes, so it isn't blind.

| Set | Right | To a person | Wrong and unreviewed |
|---|---|---|---|
| Fresh round 3 (10 cases, written with the fixes before they were run on it, committed together; run once) | 9 | 3 | 0 |
| Frozen held-out set, after the fixes (was 6 of 12 with the check) | 12 | 2 | 0 |

The one miss in round 3, "We're bringing in a contractor for Platform, so plus one there", went back to the person: a contractor isn't one of the words the rules read as an engineer, and "plus one" isn't a number they read. It's left unfixed so the round stays a clean measure. The held-out set and rounds 1 and 2 now pass after fixes made from their own misses, so they show the fixes hold, not how the reader does on new wording; round 3 is the number to quote.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Time from "what if" to an answer in a planning meeting | The point of the tool | Seconds, not a follow-up |
| Share of roadmap items with linked customer evidence | Fewer opinion fights | All |
| Commitments that slip because capacity changed | Plans that stay true | Down |
| Sales asks answered with a reason, not silence | Trust between teams | Up |

**Risks**

| Risk | Mitigation |
|---|---|
| RICE inputs are guesses dressed as numbers | Confidence is part of the score and shown on every card; the plan explains, it doesn't decide |
| Revenue weighting turns the roadmap into a sales wish list | It's a switch, off by default, and the Changes tab shows exactly what it moved |
| Focus factor hides real capacity | It's one number in one place, shown under the update |
| A model mishears "defer" as "pin" | The item must be named in the message, and every change is listed in Changes |

**Eval ideas**

- Replay last year's quarterly plans: would the score-and-fit order have kept the items that actually shipped, and which pins overruled it?
- Grouping accuracy: label 200 real signals with their backlog item and measure a model against people.
- Watch a planning meeting with and without the Changes tab: how many decisions get revisited the next week?

**What I'd build next:** signals pulled live from the support tool and CRM, effort ranges instead of points, a "what would it take" view (how many engineers to fit an item), and a link from each approved item to its ticket.

## Files

| File | Role |
|---|---|
| `roadmap.py` | Backlog, signals, teams, the score, the capacity fit and the diff |
| `intake.py` | Rule and model readers for changes, with checks |
| `eval_changes.py`, `eval/` | Change-reading eval: practice and frozen held-out sets |
| `agent.py` | Roadmap surface, pin and defer, changes, approval and the update draft |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
