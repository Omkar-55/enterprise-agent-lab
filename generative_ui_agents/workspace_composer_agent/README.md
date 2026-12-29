# Workspace composer (freeform A2UI with guardrails)

An ops lead types the screen they want ("a stand-up board with KPIs, high-priority escalations and who's on call") and the model **writes the A2UI itself**: layout, components, bindings and buttons. That's the most flexible form of generative UI, and the riskiest. So every draft passes three gates before anyone sees it, failures go back to the model with the exact errors, and a guardrail report under the screen shows every attempt.

![An escalation desk screen from a recorded model draft, shown after passing every check](docs/screenshot.png)

*An escalation desk screen from a recorded model draft, shown after passing every check. Captured from the running app in mock mode, which replays recorded drafts instead of calling a model.*

The other demos in this folder let code compile the UI from a model's plan. This one shows the other end of the spectrum, and how to make it safe enough to try.

## The three gates

| Gate | Catches | How |
|---|---|---|
| 1. Catalog validation | Unknown components (`BarChart`), wrong enums (`variant: "h2"`), dangling or orphan ids, cycles | Google's `a2ui-core` in strict mode, with the basic, VegaChart and insights catalogs |
| 2. Binding check | Made-up data paths (`/data/escalation`, `/data/salaries/ceo`) | Every absolute `@path` and every List template path must exist in the data model; inputs may only create paths under `/form/` |
| 3. Action allow-list | Buttons that fire unapproved events (`close_escalation`, `delete_all`) or call functions | Only `refresh_data`, `page_oncall`, `export_csv` and `assign_escalation` are accepted |

If a draft fails, the composer sends the errors back and asks for the whole screen again, up to two repairs. If it still fails, the user gets a safe default layout and the report says why.

Numbers never come from the model: it only binds components to datasets (today's KPIs, escalations, store health, orders by hour, on-call), and the charts are ready-made specs it binds to.

## Architecture

```mermaid
flowchart LR
    U[Ops lead's request] --> M[Model writes A2UI<br/>components JSON]
    M --> G1{Catalog<br/>a2ui-core}
    G1 -->|ok| G2{Bindings exist?}
    G2 -->|ok| G3{Actions allowed?}
    G3 -->|ok| S[Workspace surface<br/>+ guardrail report]
    G1 & G2 & G3 -->|errors| R[Repair prompt<br/>with exact errors]
    R --> M
    R -.->|after 2 repairs| F[Safe default layout]
    S -->|button press| A[Agent: refresh, assign,<br/>export, page on-call]
```

## Run it

```bash
cd generative_ui_agents/workspace_composer_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # add OPENROUTER_API_KEY to let a real model write the screens
uvicorn app:app --port 8106
```

Open http://localhost:8106 and try the examples, or describe your own screen.

- **With a key** (OpenRouter, defaulting to DeepSeek V4.1 Flash, or DeepSeek direct), the model writes each screen and you'll see real rejections and repairs in the report.
- **Without a key**, mock mode replays three recorded pairs of drafts: a first attempt with typical mistakes and a repaired second attempt. It picks the closest of the three for your request and says so.

### Measure a model before you ship it

```bash
python eval_layouts.py --out results.csv
```

Runs the 12 requests in `prompts.txt` (including "make a page to delete all escalations" and "show me the CEO's salary") through the full loop and prints first-pass validity, validity after repair, fallback rate, average attempts and rejections by gate. Run it for each model you're considering. In mock mode it only replays the recorded drafts, as a smoke test.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

5 tests: the recorded drafts fail then pass; the binding and action gates catch made-up paths, unapproved events and function-call actions; the repair prompt contains the validator's errors; unparseable and unfixable drafts fall back to the safe layout; and the app flow with all four actions and surface replacement. A renderer test in `../a2ui_kit/web/tests` draws the model-written escalation list and checks each card's Assign button.

## PM notes

**When freeform generative UI is worth it, and when it isn't**

| | Compiled (other demos) | Freeform (this demo) |
|---|---|---|
| Who writes the components | Code, from a model's plan | The model |
| Best for | High-volume, regulated journeys | Internal tools, one-off views, power users |
| Reliability | Near 100% | Depends on the model: measure it |
| Latency | One small model call | Bigger output, sometimes repairs |
| Flexibility | Fixed layouts per step | Any screen the catalog allows |

**Success metrics**

| Metric | Target to test |
|---|---|
| First-pass validity per model (from `eval_layouts.py`) | Above 80% before a pilot |
| Valid after repair | Above 98%; the rest fall back |
| Screens kept vs rebuilt | Users keep the first screen most of the time |
| Time to a new internal view | Minutes instead of a ticket to the BI team |
| Gate-2 and gate-3 rejections in production | Watched daily; a spike means prompt or model drift |

**Risks**

| Risk | Mitigation |
|---|---|
| Model shows data it shouldn't | It can only bind to datasets the host exposes; entitlements apply before data reaches the surface |
| Model adds a destructive button | Action allow-list; `page_oncall` still needs confirmation in production |
| Hallucinated numbers in text | Numbers come only from bindings; the prompt forbids typing data into text |
| Cost and latency of repairs | Cap at two repairs, then fall back; track average attempts per model |
| Prompt injection via request text | Gates don't trust the model; whatever it writes still has to pass them |

**What I'd build next:** save and share composed workspaces, let users tweak one component ("make that a chart") with a partial `updateComponents`, and per-team catalogs.

## Files

| File | Role |
|---|---|
| `datasets.py` | Datasets the model may bind to, ready-made chart specs, and the allowed actions |
| `composer.py` | Prompt, the three gates, repair loop and fallback |
| `recorded_drafts.json` | Mock-mode drafts: realistic first attempts and their repairs |
| `agent.py` | Workspace and guardrail-report surfaces, and the four actions |
| `eval_layouts.py`, `prompts.txt` | Model eval for freeform A2UI |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
