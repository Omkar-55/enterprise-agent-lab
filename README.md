# Enterprise Agent Lab

[![Voice tests](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-voice.yml/badge.svg)](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-voice.yml) [![Computer use tests](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-computer-use.yml/badge.svg)](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-computer-use.yml) [![Agent skills tests](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-agent-skills.yml/badge.svg)](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-agent-skills.yml) [![Generative UI tests](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-generative-ui.yml/badge.svg)](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-generative-ui.yml) [![Image and video tests](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-image-video.yml/badge.svg)](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-image-video.yml)

Small, working AI agents for real enterprise jobs: support calls, invoice entry, claims triage, refund approvals, credit memos. Five themes: **voice**, **computer use**, **agent skills**, **generative UI**, and **image and video**.

Each demo starts from a business problem, runs on your laptop **without an API key**, and switches to a live model when you add a DeepSeek or OpenRouter key. The READMEs explain who each demo is for, how it is built, what could go wrong and how to measure it.

| | |
|---|---|
| ![An agent registering an insurance claim in a green-screen terminal](computer_use_agents/legacy_desktop_agent/docs/claim_registration.gif) | ![Shelf photo with empty spaces boxed and the missing products named](image_video_agents/shelf_audit_agent/example_output/annotated/store_B_bay07.jpg) |
| **[Legacy desktop agent](computer_use_agents/legacy_desktop_agent)** keys claims into a green-screen terminal from screenshots alone | **[Shelf audit agent](image_video_agents/shelf_audit_agent)** finds out-of-stocks against the shelf plan |
| ![Six motor claims, each routed to fast-track, adjuster review or investigation](image_video_agents/claim_photo_triage/example_output/contact_sheet.png) | ![Six product photos before and after automatic checks and fixes](image_video_agents/catalog_image_agent/example_output/contact_sheet.png) |
| **[Claim photo triage](image_video_agents/claim_photo_triage)** routes motor claims and shows why | **[Catalog image agent](image_video_agents/catalog_image_agent)** fixes listing photos and flags wrong ones |

*All four pictures are output from offline runs on synthetic sample data.*

## What the demos have in common

- **The model does the messy part, code does the exact part.** Models read, listen, plan and draft. Totals, policy limits, matching and routing are plain, tested code.
- **People approve what matters.** Payments, refunds, customer replies and bug reports wait for a person, who sees the evidence next to the button.
- **Rules can't be talked around.** Identity checks, calling hours, refund caps and allowed actions are enforced outside the prompt.
- **Evals come with the product.** Demos ship with scenarios, golden outputs or ground truth, so you can compare models instead of guessing.

## Gallery

### 🎙️ [Voice agents](voice_agents)

| Demo | Business problem it solves |
|---|---|
| [Order support voice desk](voice_agents/order_support_voice_desk) | "Where is my order?" and return calls fill the support queue. Verifies the caller, tracks orders, books returns within policy and hands over to a person with context. |
| [Warehouse floor voice assistant](voice_agents/warehouse_floor_voice_assistant) | Pickers have their hands full. Gives the next pick, confirms the bin by check digits, takes cycle counts and logs safety incidents by voice. |
| [Payment reminder outbound call](voice_agents/payment_reminder_outbound_call) | Overdue-payment calls carry compliance risk. Checks consent and local calling hours, confirms the right person, then takes a promise to pay or routes hardship and disputes. |
| [Call quality scorer](voice_agents/call_quality_scorer) | Quality teams hear only a sample of calls. Scores every transcript for compliance and service, with coaching tips and a check against a human reviewer. |
| [Conversational IVR router](voice_agents/conversational_ivr_router) | "Press 1 for billing" menus send callers to the wrong team. Asks what the call is about, settles simple jobs and hands over with context. |

### 🖥️ [Computer use agents](computer_use_agents)

| Demo | Business problem it solves |
|---|---|
| [Invoice entry agent](computer_use_agents/invoice_entry_agent) | Vendor invoices arrive as PDFs and the finance portal has no API. Checks each invoice, keys the clean ones and asks before every submit. |
| [QA regression agent](computer_use_agents/qa_regression_agent) | Release checks are still manual checklists. Runs a plain-English checklist in a real browser and drafts bugs with steps and screenshots. |
| [Settlement reconciliation agent](computer_use_agents/settlement_recon_agent) | Gateway payouts and bank credits sit in two portals with no export. Collects both, matches them in code and lists the breaks. Read-only. |
| [Helpdesk + CRM agent](computer_use_agents/helpdesk_crm_agent) | Support staff copy customer context between two apps. Triages tickets by the team's written rules and drafts replies for approval. |
| [Legacy desktop agent](computer_use_agents/legacy_desktop_agent) | Claims get re-typed into a green-screen system. Works from pixels only, with approval before each registration. |
| [Supplier price monitor](computer_use_agents/supplier_price_monitor) | Distributors change web prices after the contract is signed. Checks two supplier portals against contract prices and drafts a query to each supplier. Read-only. |

### 🧰 [Agent skills](agent_skills)

Folders in the open [Agent Skills](https://agentskills.io/specification) format that an agent loads on demand, usable in Claude Code.

| Skill | Business problem it solves |
|---|---|
| [Bank statement underwriting](agent_skills/skills/bank-statement-underwriting) | Turns a raw statement into a credit memo: income, obligations, bounces and the largest new instalment within policy. |
| [Financial ratio review](agent_skills/skills/financial-ratio-review) | Turns three years of financials into a credit or supplier-risk note, rated against sector bands. |
| [Invoice three-way match](agent_skills/skills/invoice-three-way-match) | Compares invoices with orders and goods receipts, then holds overbilled, duplicate or unordered ones before payment. |
| [Contract obligations](agent_skills/skills/contract-obligations) | Pulls renewal dates, notice periods and penalties out of vendor contracts into a tracker, with a quote behind each one. |
| [Support ticket triage](agent_skills/skills/support-ticket-triage) | Puts raw tickets in a queue ordered by what will breach its service deadline first. |
| [Supply chain exceptions](agent_skills/skills/supply-chain-exceptions) | Finds late orders, stuck shipments and coming stock-outs for the daily planning call. |
| [Eval case writer](agent_skills/skills/eval-case-writer) | Turns a product spec into a checked evaluation set, then scores a model's outputs against it. |
| [PRD and launch brief](agent_skills/skills/prd-launch-brief) | Drafts or reviews a requirements doc for an AI feature and flags missing metrics, evals and kill switches. |
| [Metric definition check](agent_skills/skills/metric-definition-check) | A dashboard number can differ from its written definition. Tests the metric's SQL against the definition before launch. |
| [A/B test readout](agent_skills/skills/ab-test-readout) | Experiments get called too early or on broken data. Checks the test before giving a ship, wait or stop recommendation. |

### 🧩 [Generative UI agents](generative_ui_agents)

Agents that answer with working screens instead of paragraphs, built on the [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) protocol.

| Demo | Business problem it solves |
|---|---|
| [Claims intake agent](generative_ui_agents/claims_intake_agent) | Claim forms ask everyone everything. Builds a short, pre-filled form from the customer's own story. |
| [Sales insights agent](generative_ui_agents/sales_insights_agent) | Dashboards rarely match the question asked. Answers a sales question with a small dashboard you can filter. |
| [Refund approval agent](generative_ui_agents/refund_approval_agent) | Refund decisions are slow by hand and risky when automated. Prepares the case; a support lead decides within limits. |
| [Loan offer agent](generative_ui_agents/loan_offer_agent) | Borrowers can't see what a loan will cost them. Shows eligible offers with live instalments and a key facts statement. |
| [MCP Apps vs A2UI](generative_ui_agents/mcp_apps_vs_a2ui) | Which UI protocol should a product team pick? One missed-delivery flow built both ways, side by side. |
| [Workspace composer](generative_ui_agents/workspace_composer_agent) | Operations teams wait on engineers for new screens. The model designs the screen, and three checks decide whether it is shown. |
| [Service request agent](generative_ui_agents/service_request_agent) | IT and HR requests bounce because of wrong forms and unclear approvers. One message opens the right form and approval chain. |
| [Incident war room](generative_ui_agents/incident_war_room_agent) | On-call engineers lose the first minutes of an outage gathering context. Groups alerts, names the likely cause and keeps one live screen; people confirm the rollback. |
| [Procurement quote agent](generative_ui_agents/procurement_quote_agent) | Vendor quotes arrive in shapes that can't be compared. Prices them like for like, checks purchasing policy and drafts the award for a buyer. |

### 🖼️ [Image and video agents](image_video_agents)

| Demo | Business problem it solves |
|---|---|
| [Process video to SOP](image_video_agents/process_video_to_sop) | Know-how lives in screen recordings. Writes a step-by-step procedure with screenshots and blurs personal data. |
| [Catalog image agent](image_video_agents/catalog_image_agent) | Marketplaces suppress listings over image rules. Checks and fixes product photos, and catches photos linked to the wrong product. |
| [Shelf audit agent](image_video_agents/shelf_audit_agent) | Empty slots and wrong price tags cost sales for days. Compares a shelf photo with the plan and writes the store's task list. |
| [Claim photo triage](image_video_agents/claim_photo_triage) | Small honest motor claims wait behind suspicious ones. Fast-tracks clean claims and refers reused or edited photos. |
| [Video ad compliance](image_video_agents/video_ad_compliance) | Fund and finance ads break rules in the small print. Checks each video for banned claims, missing footnotes and disclaimers that are too short or too small. |
| [Field inspection checker](image_video_agents/field_inspection_checker) | Technicians close jobs with missing or reused photos. Checks each job's photos against the job sheet, then accepts it, returns it or sends it to audit. |

## Quick start

You need Python 3.11 or newer. This demo opens in your browser and needs no key:

```bash
git clone https://github.com/Omkar-55/enterprise-agent-lab.git
cd enterprise-agent-lab/generative_ui_agents/refund_approval_agent
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app:app --port 8103                          # open http://localhost:8103
```

Every other demo has its own quick start in its README. Three have extra needs: the browser demos under `computer_use_agents` need `python -m playwright install chromium`, the video demo needs `ffmpeg`, and the voice pages need Chrome or Edge for the microphone.

### Use a live model

Copy the demo's `.env.example` to `.env` and add **one** key:

| Key | Default model |
|---|---|
| `DEEPSEEK_API_KEY` | `deepseek-flash` |
| `OPENROUTER_API_KEY` | `deepseek/deepseek-v4.1-flash`, or any OpenRouter model that supports what the demo needs |

The `computer_use_agents` demos also need `--planner deepseek` or `--planner openrouter` on the command. The skills run inside Claude Code; a key is only needed for their with-and-without-skill comparison. Some demos accept other providers too, and their READMEs say which.

## How it's tested

[GitHub Actions](https://github.com/Omkar-55/enterprise-agent-lab/actions) runs a theme's offline tests whenever that theme changes, with no keys:

| Theme | What the tests do |
|---|---|
| Voice | Policy rules, spoken-number parsing, the web API, and scripted calls graded on what the agent did |
| Computer use | The agents work through mock business apps in a real Chromium browser, or a simulated terminal |
| Agent skills | Scripts compared with saved correct outputs, plus format checks on every skill |
| Generative UI | Full user flows, with every screen validated by Google's `a2ui-core` library, plus renderer tests |
| Image and video | The full pipeline on synthetic samples, scored against known answers |

## What isn't proven yet

- **No demo has been run on a live model yet.** The model code is tested against stand-in models and mocked responses only. Offline mode uses rules, scripts or canned responses.
- **Offline scores measure the code around the model, not the model.** Quality, speed and cost with a real model are still to be measured. Cost figures in the READMEs are estimates from published prices.
- **Voice quality is untested.** The tests use text. Accents, background noise and interruptions need real calls.
- **All data is synthetic**, and the business systems are mock apps. Targets in the "PM notes" are proposals, not results.

These are demos to learn from and build on, not production systems.

## License

[MIT](LICENSE)
