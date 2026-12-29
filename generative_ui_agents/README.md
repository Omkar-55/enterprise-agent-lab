# Generative UI agents

Agents that answer with **interface, not just text**: forms, dashboards, approval cards, war rooms and planning screens built for the person in front of them, and updated in place as the work moves. Twenty-five enterprise use cases, from insurance claims to incident response to contract review, including two whose screens update live while a long job runs. Three of them also run as MCP servers you can add to an MCP client on your own laptop ([below](#use-as-mcp-servers)). All demos speak [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/), Google's open protocol for agent-generated UI, and all run without any API key.

## Start here

Short on time? Open these four first. Each shows a different side of generative UI, and you can **[click through recorded runs of all four, and the experiment readout, in your browser](./static_demos)** without installing anything.

| | Demo | Why it's worth a look |
|---|---|---|
| <img src="./roadmap_planner_agent/docs/screenshot.png" width="260" alt="Roadmap after pinning single sign-on"> | [Roadmap planner](./roadmap_planner_agent) | A product manager's quarter: customer signals grouped into a backlog, RICE-scored and fitted to each team's capacity. Pin what must ship or say "Mobile loses an engineer", and the Changes tab says what got bumped and the exact capacity reason |
| <img src="./workspace_composer_agent/docs/screenshot.png" width="260" alt="Escalation desk composed by the model"> | [Workspace composer](./workspace_composer_agent) | The model writes the whole screen itself, and six checks (catalog, data bindings, allowed actions, content, shape, typed figures) stop a bad draft before anyone sees it. **Guardrail eval:** 25 of 25 bad drafts caught, 0 of 11 good ones rejected, 4 known gaps listed |
| <img src="./incident_war_room_agent/docs/screenshot.png" width="260" alt="Incident war room"> | [Incident war room](./incident_war_room_agent) | One live screen for an outage: the agent groups alerts and runs read-only checks, people run the rollback, and every new signal updates the screens already open. **Scenario eval:** 12 of 12 alert scenarios and 6 of 6 held-out ones grouped with the right suspect |
| <img src="./bank_reconciliation_agent/docs/screenshot.png" width="260" alt="Bank reconciliation paused after a rule was added"> | [Bank reconciliation](./bank_reconciliation_agent) | A long month-end run whose screen updates live, batch by batch. Pause it, correct a rule in plain words ("allow up to ₹50 short as bank charges"), watch earlier exceptions get checked again, and resume. Possible duplicate payments are never matched automatically. **Run:** 41 of 47 lines matched with three corrections, against 32 with none |

Every demo folder has a screenshot at the top of its README, taken from the running app. These four also have a short GIF of the demo in use.

## Tested against models that misbehave

[`hostile_model_checks`](./hostile_model_checks) runs every demo that calls a model against fake models that approve without review, invent figures, add a button for an action that isn't allowed, return broken or endless output, or obey instructions planted in customer text. The first run found three that let something through (loan offer, claims intake and the workspace composer); all three are fixed with tests, and the sweep runs in CI on every demo that calls a model (25, with the policy answer desk).

## Try it without installing anything

[`static_demos`](./static_demos) is a static site with recorded offline runs of the four demos above and the [experiment readout](./experiment_readout_agent): each was driven through the real app in mock mode and replays step by step through the same A2UI renderer, labelled as a recording. Serve the folder with any static file server (`python -m http.server`), or publish it with GitHub Pages. CI re-records the runs and fails if they no longer match the code. Its landing page also shows two featured demos from each of the other four themes (voice, computer use, image and video, agent skills), with their scores and links to the code.

## Use as MCP servers

Three demos also ship as MCP servers with an interactive MCP Apps view, so you can add them to an MCP client on your own laptop: [Procurement quote comparison](./procurement_quote_agent#use-it-from-an-mcp-client) (`quote-desk`), [Access review](./access_review_agent#use-it-from-an-mcp-client) (`access-review`) and [Deal desk](./deal_desk_agent#use-it-from-an-mcp-client) (`deal-desk`, whose view re-prices and changes the approver as you move the discount). Each README has the config to paste. [MCP Apps vs A2UI](./mcp_apps_vs_a2ui) shows the same idea side by side with A2UI.

## Evals

Twelve demos carry a scenario eval you can run with no key, all at once:

```bash
cd generative_ui_agents
./run_evals.sh              # rules only
./run_evals.sh --compare    # rules and your model side by side (put your key in generative_ui_agents/.env)
```

Each eval has a development set (what the rules are improved against) and a frozen test set that never changes the rules. Four of them, where a wrong reading could lead to a wrong decision, also have an unseen set written after the last change and run once (committed in the same commit as that change, so the history can't show the order), and a **fail-safe**: when the reader isn't sure, the case goes to a person instead of being decided. For those four, two numbers matter: how often it's right, and how often it's wrong with nobody asked. Where a result also says how many went "to a person", that counts every case sent back, including ones where sending it back was the right answer (a "thanks" gets "Which one?"), so it can overlap with the right ones and the three numbers can add up to more than the total.

| Demo | What's measured | Test set (frozen) | Unseen set: right · wrong and unreviewed |
|---|---|---|---|
| [Refund approval](./refund_approval_agent) | Reading customer messages | 7 of 8 right, 1 unreviewed | 0 of 6 · 0 (all six sent to a person) |
| [Contract review](./contract_review_agent) | Reading playbook terms from clauses | 15 of 15 right | 0 of 6 · 2 |
| [Deal desk](./deal_desk_agent) | Reading a deal request | 6 of 6 right | 4 of 6 · 1 |
| [Fraud case review](./fraud_case_review_agent) | Scorecard action against an analyst's | 10 of 10 right | 2 of 6 · 3 (all too lenient) |
| [Workspace composer](./workspace_composer_agent) | Guardrails stop bad model-written screens | 26 of 26 bad caught, 0 of 11 good rejected | 3 known gaps listed |
| [Incident war room](./incident_war_room_agent) | Alert grouping and the suspect service | 12 of 12, held out 6 of 6 | |
| [Procurement quote comparison](./procurement_quote_agent) | Reading vendor quotes | 1 of 6 quotes, 87% of fields | |
| [Claims intake](./claims_intake_agent) | Claim type and pre-filled fields | 5 of 8 messages, 92% of fields; the customer confirms every field | |
| [Bank reconciliation](./bank_reconciliation_agent) | Matching statement lines and reading corrections | Dev 20 of 20; held out 12 of 14, 1 wrong and unreviewed (an ambiguous split); fresh rounds with the shared check below | |
| [Vendor due diligence](./vendor_due_diligence_agent) | Recommendation from findings, what a document resolves | First held out 10 of 13 (a promise read as signed; Type 1 as Type II), both fixed; fresh held out 13 of 14, 1 wrong and unreviewed ("They'll send the signed DPA"), 0 with the shared check below | |
| [Roadmap planner](./roadmap_planner_agent) | Reading changes to the plan in plain words | Practice 16 of 16; held out 5 of 12, 6 to a person, 2 wrong and unreviewed (a "what if" read as a defer; "keep ... out" read as a pin), 1 with the shared check below; after fixes from those misses, a new round written with the fixes (committed together): 9 of 10, 0 wrong and unreviewed | |
| [Experiment readout](./experiment_readout_agent) | Reading questions about A/B tests (which test; readout, ship early, segment) | Practice 18 of 18; held out 6 of 12, 4 to a person, 3 wrong and unreviewed (two segment questions and "wrap up this week" got the plain readout), 1 with the shared check below; after fixes from those misses, a new round written with the fixes (committed together): 9 of 10, 0 wrong and unreviewed | |

**A shared check for words that flip the meaning.** Across the four readers that act on plain words (roadmap changes, A/B test questions, vendor documents, bank corrections), every unreviewed held-out miss had the same shape: the right nouns and verb, and a missed word that changed the meaning ("except", "what if", "don't", "will", a filter the rules don't know). [`a2ui_kit/guard.py`](./a2ui_kit/guard.py) looks for those words before a reading is acted on, in front of the rules and the model reader alike; when it finds one, nothing changes and the person is asked to rephrase. It has its own practice cases (`a2ui_kit/guard_cases.jsonl`). Two fresh rounds were written for it and pushed before being run:

**What the history can and can't show.** Fresh rounds 1 and 2 below were each pushed in a commit of their own, before the shared check was pushed. Most other held-out and unseen sets were committed in the same commit as the rule changes they say they came after, so for those the order rests on the build notes, not on git. From Dec 29 on, a new set is pushed in its own commit before it is run, or the README doesn't claim the order.

| Four readers together | Right, without → with the check | Wrong and unreviewed, without → with |
|---|---|---|
| Fresh round 1: 40 cases, written before the check existed (same author, so not blind) | 23 → 34 | 15 → 2 |
| Fresh round 2: 32 cases, written after the check was written, pushed before the check was pushed or run; run once | 24 → 25 | 6 → 4 |
| Frozen held-out sets (50 cases, seen before) | 36 → 37 | 7 → 3 |

Round 2 is the honest number: a third fewer wrong changes with nobody asked, for three more questions in 32 (two of them about wordings it could have acted on, like "can't slip again"). The four it still lets through ("in Mumbai", "though it names their old address", "signed by the vendor only", "for NEFT only") are in each demo's README and left as they are.

The test sets were seen once before this round's changes, so treat their numbers as optimistic; the unseen numbers are the honest ones. None of these has been run with a model yet. `--compare` is there so rules and model can be judged on the same cases before anyone relies on the model.

## All demos

| Demo | Enterprise use case | What the agent renders | Port |
|---|---|---|---|
| [Claims intake agent](./claims_intake_agent) | Insurance first notice of loss | Pre-filled claim form with validation → review card with triage → confirmation | 8101 |
| [Sales insights agent](./sales_insights_agent) | Sales and ops analytics (consumer goods, India) | KPI tiles, narrative, chart, table and filters that update in place | 8102 |
| [Refund approval agent](./refund_approval_agent) | E-commerce customer support, human in the loop | Ticket queue → approval card with policy checks → audit receipt | 8103 |
| [Loan offer agent](./loan_offer_agent) | Retail banking, personal loans | Eligible offers, sliders with a live EMI from A2UI 1.0 agent functions, Key Fact Statement | 8104 |
| [MCP Apps vs A2UI](./mcp_apps_vs_a2ui) | Parcel delivery exceptions | The same MCP tools as a server-authored MCP App (iframe) and as host-drawn A2UI, side by side | 8105 |
| [Workspace composer](./workspace_composer_agent) | Quick-commerce ops screens | The model writes the A2UI itself; catalog, binding and action checks, repair loop, guardrail report and a model eval | 8106 |
| [Service request agent](./service_request_agent) | IT and HR requests: app access, hardware, leave | Right form from one message, approval chain with segregation of duties, approver inbox; one decision updates two surfaces in place | 8107 |
| [Incident war room](./incident_war_room_agent) | On-call and SRE | Alerts grouped by dependency and time, suspect deploy, severity matrix, typed-confirmation rollback, gated status page, live updates, postmortem draft | 8108 |
| [Procurement quote comparison](./procurement_quote_agent) | Procurement and finance | Five quote formats priced like for like (GST, FX, warranty, payment terms), RFQ and vendor checks, slider weights, award policy; model numbers must appear in the quote text | 8109 |
| [Shift roster](./shift_roster_agent) | Store and warehouse operations | Forecast to staffing, a roster that never breaks labour rules, changes in plain words repaired with minimal moves, exceptions need a reason | 8110 |
| [Deal desk](./deal_desk_agent) | B2B sales and finance | Quote from a sentence, automatic discounts, margin floor and approval tiers, sliders, and alternative deal structures that need less approval | 8111 |
| [Contract review](./contract_review_agent) | Procurement and legal | Vendor clauses graded against a playbook, a decision per clause card, reds only legal can accept, a negotiation pack; model values need an evidence quote | 8112 |
| [Replenishment planner](./replenishment_planner_agent) | Supply chain planning | Safety stock and reorder points by service level, spikes left out, case packs, minimums, shelf life and space caps, decision cards and PO drafts | 8113 |
| [Media mix planner](./media_mix_planner_agent) | Marketing | A campaign budget split across channels on diminishing-returns curves, two Vega charts, sliders to compare your own split, brand-safety and CMO reviews | 8114 |
| [Onboarding plan](./onboarding_plan_agent) | HR, IT and facilities | Every team's new-hire tasks worked back from day 1 in working days, prerequisites enforced, late tasks flagged with fallbacks, start date moved in words | 8115 |
| [Fraud case review](./fraud_case_review_agent) | Banking fraud operations | Alert queue ranked by an explainable points scorecard, case card with timeline and reasons, four-eyes release, report draft whose numbers must match the case | 8116 |
| [Travel request](./travel_request_agent) | Corporate travel and finance | Flights and hotels marked in policy, needs a reason or blocked with the rule shown, one reason for all exceptions, approvers worked out, nothing booked | 8117 |
| [Field service dispatch](./field_service_dispatch_agent) | Facilities and field service | Day plan across technicians by skill, shift, travel and parts; re-plans when someone's off or a P0 comes in, keeping started stops; overrides show their SLA cost | 8118 |
| [Access review](./access_review_agent) | IT security, audit and finance | Quarterly access review with a reason for every keep or revoke (leaver, mover, unused, segregation-of-duties conflict), conflicts enforced, controls recorded, certify only when complete | 8119 |
| [Quality deviation](./quality_deviation_agent) | Manufacturing quality | Non-conformance report from an operator's message: severity from the control plan, every batch since the last good check (shipped ones flagged), no "use as is" on safety parts, close only when complete | 8120 |
| [Bank reconciliation](./bank_reconciliation_agent) | Finance month-end close | **Live updates:** a long reconciliation streams batch by batch into one surface; pause, correct a rule in words, earlier exceptions re-checked, resume; duplicates never auto-matched | 8121 |
| [Vendor due diligence](./vendor_due_diligence_agent) | Third-party risk and procurement | **Live updates:** ten checks stream evidence with sources as it's found; a possible sanctions match goes to a person while the run continues; documents received resolve findings; recommendation and conditions | 8122 |
| [Roadmap planner](./roadmap_planner_agent) | Product management | Customer signals grouped into a backlog, RICE-scored and fitted to each team's capacity; pin, defer or change capacity in words and see what got bumped and why; approve for a stakeholder update draft | 8123 |
| [Experiment readout](./experiment_readout_agent) | Product analytics, A/B tests | Sample-ratio and peeking checks first, guardrails against their margins, intervals and an interval chart, then a decision (ship, watch, keep running, stop, don't trust) and a readout draft | 8124 |
| [Privacy request desk](./privacy_request_agent) | Privacy and data protection | Data subject requests: deadline, identity check, every record with what happens to it and why (tax retention, legal hold, suppression list), redaction of other people's details, a response draft, and approval with a typed confirmation for deletions | 8125 |
| [Policy answer desk](./policy_answer_agent) | HR, finance and IT policy | Employee policy questions answered with quotes checked word for word against the current policy, the employee's own case worked out in code, a known conflict resolved to the newer policy and flagged, and gaps or exception requests drafted to the owner instead of guessed | 8126 |

Shared code lives in [`a2ui_kit`](./a2ui_kit): message builders, a validator that runs Google's reference `a2ui-core` library in strict mode, a provider-neutral LLM call, and a small browser renderer with a **protocol inspector** that shows every A2UI message on the wire. The renderer handles keyboard and screen readers for every demo: tabs follow the WAI-ARIA pattern (one tab stop, arrow keys, Home and End), a disabled button says why, field errors are tied to their fields and announced, status badges announce changes, charts and KPI tiles have names, and keyboard focus is always visible. An optional server-sent event stream lets a long-running agent update its screen as it works.

## Quick start

```bash
cd generative_ui_agents/claims_intake_agent      # or any other demo folder
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --port 8101                      # ports 8101 to 8116, see the table
```

Mock mode needs no key. To use a model, copy `.env.example` to `.env` and set `OPENROUTER_API_KEY` (default model `deepseek/deepseek-v4.1-flash`) or `DEEPSEEK_API_KEY`. Anthropic, Gemini and OpenAI also work through `LLM_PROVIDER`.

## Five design choices worth stealing

1. **The model plans, code decides.** The LLM returns a small, schema-checked plan (which form fields, which query). Python turns it into UI and computes every number and every business rule. That keeps hallucinated figures and invented questions out of the product.
2. **Validate generated UI like you validate generated SQL.** Every message goes through the official `a2ui-core` validator in strict mode: unknown components, wrong enum values, dangling or orphan ids are rejected before the browser sees them. When the model writes A2UI directly (the workspace composer, or the claims demo's `freeform` mode), a rejection goes back to the model with the exact errors, and repeated failure falls back to a safe layout. The composer also checks that every binding points at real data and every button fires an approved action.
3. **The agent prepares, a person decides.** The refund demo shows the approval pattern: policy checks and a recommendation on the card, `@checks` that disable Approve above the approver's limit, a server that re-checks everything, and an audit trail that records every override.
4. **Keep the rules on the server, keep the UI live.** The loan demo binds its EMI tile and its affordability check to A2UI 1.0 *agent functions*. The renderer can't run them, so it sends `callAgentFunction` and the agent answers. Pricing and credit rules never leave the server, yet the sliders feel instant.
5. **Catalogs are your design system.** One surface mixes the A2UI basic catalog, the official VegaChart catalog and a custom insights catalog (KPI tile, data table, status badge); a lending catalog declares the agent functions. New components are added by publishing a catalog, not by forking the protocol.

## Generative UI protocols in one table

There are three layers people often mix up. They complement each other.

| | **A2UI** | **AG-UI** | **MCP Apps** (grew out of MCP-UI) |
|---|---|---|---|
| Started by | Google (1.0 in Dec 2026) | CopilotKit | MCP community; official MCP extension since Jan 2026 |
| What it standardises | The **UI payload**: declarative JSON components plus a data model | The **live channel** between agent and front end: streamed events, state sync, tool calls | **UI delivered by a tool**: an HTML resource (`ui://`) shown in a sandboxed iframe |
| Who draws the UI | The host app, with its own native components | The host app (AG-UI carries whatever UI format you choose) | The tool author's HTML, inside the host |
| Look and feel | Host's design system | Host's design system | Tool author's styling |
| Security model | Data only, no code; host renders only catalog components | Depends on the payload | Code runs, isolated in an iframe sandbox |
| Best for | Agents in your own apps, many surfaces (web, mobile, chat) with one brand | Copilot-style apps that need streaming and shared state | Rich, bespoke widgets shipped with an MCP server into chat hosts |
| Used in these demos | All of them | No (plain HTTP here; A2UI can ride on AG-UI or A2A) | Yes, in [MCP Apps vs A2UI](./mcp_apps_vs_a2ui) |

**PM take:** pick A2UI when brand consistency and safety matter more than pixel freedom (banking, insurance, internal tools), MCP Apps when a third party ships a widget into someone else's chat, and AG-UI as the transport when you need streaming and two-way state. They stack: an agent can emit A2UI over AG-UI and also call MCP tools.

## What is and isn't tested

- **Tested in a sandbox:** 214 Python tests across the twenty-six demos, the misbehaving-model sweep and the recorded-runs site (mock mode plus scripted fake models for the LLM paths), 27 browser tests in jsdom (A2UI renderer, keyboard and screen-reader checks, and four MCP App views) (`cd a2ui_kit/web && npm install && npm test`), all twenty-five servers started and answered real HTTP requests; the two live-updating demos were also driven in headless Chromium. On Dec 29 every demo was walked as a first-time visitor at desktop and phone width (390 px): no horizontal scrolling, example chips send on one click, a greeting that matches no case gets a hint instead of an empty screen, and the open tab stays open when the screen updates.
- **Screenshots:** taken in headless Chromium from each running app in mock mode (`a2ui_kit/web/tools/screenshots`). The Vega chart library was served from npm for the screenshot because the build sandbox can't reach the CDN; the apps themselves load it from the CDN.
- **Not tested here:** live calls to OpenRouter, DeepSeek or other providers, so the composer's eval has only run in mock mode (no keys in the build sandbox).

## Sources

- A2UI v1.0 specification: https://a2ui.org/specification/v1.0-a2ui/
- A2UI repository, catalogs and official renderers: https://github.com/google/A2UI
- MCP Apps announcement: https://blog.modelcontextprotocol.io/posts/2026-01-26-mcp-apps/
- CopilotKit's comparison of AG-UI, MCP-UI and A2UI: https://copilotkit.ai/blog/the-state-of-agentic-ui-comparing-ag-ui-mcp-ui-and-a2ui-protocols
