# Enterprise Agent Lab

[![Voice tests](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-voice.yml/badge.svg)](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-voice.yml) [![Computer use tests](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-computer-use.yml/badge.svg)](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-computer-use.yml) [![Agent skills tests](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-agent-skills.yml/badge.svg)](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-agent-skills.yml) [![Generative UI tests](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-generative-ui.yml/badge.svg)](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-generative-ui.yml) [![Image and video tests](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-image-video.yml/badge.svg)](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-image-video.yml)

Small, working AI agents for real enterprise jobs: support calls, invoice entry, claims triage, refund approvals, credit memos. Five themes: **voice**, **computer use**, **agent skills**, **generative UI**, and **image and video**.

Each demo starts from a business problem, runs on your laptop **without an API key**, and switches to a live model when you add a DeepSeek or OpenRouter key. The READMEs explain who each demo is for, how it is built, what could go wrong and how to measure it.

**Building your own agent?** The [bad-model check](voice_agents/tools/bad_model_check) swaps its model for a fake one that lies, loops and sends broken data, then shows what would reach your users. It needs no key. The loop most tutorials end with scores 0 of 7.

## Start here

One demo per theme, if you only have a few minutes. You can also [play recorded runs](generative_ui_agents/static_demos) of five generative UI demos with nothing but Python installed.

<!-- Live site: after GitHub Pages is on and "Publish recorded demos" has run, replace the sentence above that starts "You can also" with:
You can also **[click through recorded runs in your browser](https://omkar-55.github.io/enterprise-agent-lab/)** of five generative UI demos, with nothing to install. -->

| See it work | Why start with this one |
|---|---|
| <a href="voice_agents/lpg_refill_hinglish_line"><img src="voice_agents/lpg_refill_hinglish_line/docs/screenshot.png" width="420" alt="A caller booking a gas refill in mixed Hindi and English, with the agent's actions alongside"></a> | 🎙️ **Voice**<br>**[Gas refill line](voice_agents/lpg_refill_hinglish_line)** books cooking gas for callers who mix Hindi and English in one sentence, and puts leak reports first.<br>**Fresh held-out calls: 4 of 4** |
| <a href="computer_use_agents/invoice_entry_agent"><img src="computer_use_agents/invoice_entry_agent/docs/run.gif" width="420" alt="The agent typing vendor invoices into an old finance portal"></a> | 🖥️ **Computer use**<br>**[Invoice entry agent](computer_use_agents/invoice_entry_agent)** reads vendor PDFs and types them into an old finance portal that has no API. A person approves every submit.<br>**Injected failures recovered: 10 of 11** |
| *A 97-row bank statement goes in. Out comes: fixed obligations at 67.4% of income with the new loan, against a 55% limit, so refer to a credit officer.* | 🧰 **Agent skills**<br>**[Bank statement underwriting](agent_skills/skills/bank-statement-underwriting)** shows the split that makes skills useful: a script gets every number right, and the model writes the credit memo. |
| <a href="generative_ui_agents/roadmap_planner_agent"><img src="generative_ui_agents/roadmap_planner_agent/docs/demo.gif" width="420" alt="Pinning a feature on a quarterly roadmap and seeing what gets bumped"></a> | 🧩 **Generative UI**<br>**[Roadmap planner](generative_ui_agents/roadmap_planner_agent)** fits customer requests to what each team can build this quarter. Pin a feature or lose an engineer, and it shows what gets bumped and why. |
| <a href="image_video_agents/claim_photo_triage"><img src="image_video_agents/claim_photo_triage/example_output/contact_sheet.png" width="420" alt="Six motor claims, each routed to fast-track, adjuster review or investigation"></a> | 🖼️ **Image and video**<br>**[Claim photo triage](image_video_agents/claim_photo_triage)** fast-tracks clean motor claims and sends reused or edited photos to an investigator, with the reason. |

*Held-out cases are never used to improve the demo they test. Injected failures include an expired session, a popup and a changed layout. Scores and pictures come from offline runs on synthetic data, without a model.*

## What the demos have in common

- **The model does the messy part, code does the exact part.** Models read, listen, plan and draft. Totals, policy limits, matching and routing are plain, tested code.
- **People approve what matters.** Payments, refunds, customer replies and bug reports wait for a person, who sees the evidence next to the button.
- **Rules can't be talked around.** Identity checks, calling hours, refund caps and allowed actions are enforced outside the prompt.
- **Evals come with the product.** Demos ship with scenarios, golden outputs or ground truth, so you can compare models instead of guessing.

## What testing taught us

- **An agent can say it did something it never did.** Before any real model was tried, a fake one said "I've refunded you" without doing anything. Those words reached the caller in all 15 voice demos that had a model mode. Code now replaces such claims, though it can't catch every wording. [What was tested](voice_agents#model-mode-tested-with-a-model-that-misbehaves)
- **A lost session can hide a finished payment.** When the login expired just as Submit was pressed, the first invoice agent keyed the invoice again, and only the portal's duplicate check stopped a second payment. Agents now look the result up before any redo. Across 15 demos they recovered from 143 of 158 planted failures. [What broke when we broke the page](computer_use_agents/WHAT_BROKE.md)
- **Pages can hide text that only the model reads.** Six of seven hiding tricks, such as white on white or tiny type, put planted instructions in front of the computer use agents. Those six are now filtered out, and approval gates hold even if a model obeys the page. [The tricks tried](computer_use_agents/cua_kit/docs/injection_report.md)
- **Fix the cause, not the example.** Missed calls in seven voice demos came down to three causes, and one shared fix took them from 12 to 24 of 28 on calls written before the fix. [Voice lessons](voice_agents/LESSONS.md)
- **Real files are messy.** Five skills passed 4 of 15 messy files both before and after fixes that covered only the spellings already seen. Reading by meaning took the next set from 1 to 10 of 11. Then a separate AI helper that hadn't seen the code wrote 39 new cases for eight skills, and 28 passed on the first run. [What messy files taught us](agent_skills/MESSY_FILES.md)

All of this is offline testing. Nothing here has run on a live model yet; [one command](tools/live_run) is ready to do it.

## Gallery

113 demos and skills: 21 voice, 15 computer use, 34 agent skills, 26 generative UI and 17 image and video.

### 🎙️ [Voice agents](voice_agents)

<details>
<summary><b>See all 21 demos</b></summary>

| Demo | Business problem it solves |
|---|---|
| [Order support voice desk](voice_agents/order_support_voice_desk) | "Where is my order?" and return calls fill the support queue. Verifies the caller, tracks orders, books returns within policy and hands over to a person with context. |
| [Warehouse floor voice assistant](voice_agents/warehouse_floor_voice_assistant) | Pickers have their hands full. Gives the next pick, confirms the bin by check digits, takes cycle counts and logs safety incidents by voice. |
| [Payment reminder outbound call](voice_agents/payment_reminder_outbound_call) | Overdue-payment calls carry compliance risk. Checks consent and local calling hours, confirms the right person, then takes a promise to pay or routes hardship and disputes. |
| [Call quality scorer](voice_agents/call_quality_scorer) | Quality teams hear only a sample of calls. Scores every transcript for compliance and service, with coaching tips and a check against a human reviewer. |
| [Conversational IVR router](voice_agents/conversational_ivr_router) | "Press 1 for billing" menus send callers to the wrong team. Asks what the call is about, settles simple jobs and hands over with context. |
| [Vehicle service booking](voice_agents/vehicle_service_booking) | Workshop booking lines tie up advisors. Turns a described fault into jobs, a price estimate and a slot that has the right bay and technician. |
| [Retailer voice ordering](voice_agents/retailer_voice_ordering) | Shop owners order by phone in mixed Hindi and English. Matches nicknames to the catalogue, checks stock and credit, and reads the order back. |
| [Post-visit survey caller](voice_agents/post_call_survey_agent) | Survey scores arrive without reasons. Calls after a repair visit, codes the reason and routes safety issues urgently. |
| [Live agent assist](voice_agents/live_agent_assist) | Support agents miss disclosures and warning signs mid-call. Prompts them line by line, then writes the summary and wrap-up code. |
| [Candidate phone screen](voice_agents/candidate_phone_screen) | High-volume hiring stalls at the first call. Asks every applicant the same approved questions and books interviews; recruiters decide. |
| [Gas refill line (Hindi and English)](voice_agents/lpg_refill_hinglish_line) | Indian callers mix Hindi and English in one sentence. Understands both scripts and odd spellings, books the refill and puts gas leaks first. |
| [Hotel guest services](voice_agents/hotel_guest_services) | Room requests get lost between departments. Turns a guest's call into the right ticket or booking and never reveals who is staying. |
| [Motor claim intake](voice_agents/motor_claim_intake) | The first call after an accident is stressful and repetitive. Checks everyone is safe, asks only what is missing, sends a tow truck and registers the claim. |
| [IT service desk line](voice_agents/it_helpdesk_voice_line) | Password and access calls are a target for impersonators. Changes nothing until the employee approves it on their own registered phone. |
| [Clinic appointment line](voice_agents/clinic_appointment_line) | Clinic phones mix bookings with emergencies. Checks for warning signs first, then books with the right doctor and never gives medical advice. |
| [Courier pickup line](voice_agents/courier_pickup_line) | Pickup calls go wrong on weight, address and banned items. Refuses prohibited goods, prices the parcel and reads everything back before booking. |
| [Card block helpline](voice_agents/card_block_helpline) | A lost card needs blocking in seconds. Blocks or locks it, raises disputes after full checks and never asks for a card number, PIN or code. |
| [Incident bridge scribe](voice_agents/incident_bridge_scribe) | Decisions and owners get lost on outage calls. Listens to everyone, records actions and decisions, and speaks only when asked. |
| [Shift fill caller](voice_agents/shift_fill_caller) | Managers phone down a list to cover a last-minute gap. Calls eligible staff one at a time, in a fair order, until someone says yes. |
| [Discovery interviewer](voice_agents/discovery_interviewer) | Product teams need more customer interviews than they have time for. Asks the guide word for word and ties every finding to a quote. |
| [Warm handover desk](voice_agents/warm_handover_desk) | Callers repeat everything when a bot transfers them. Briefs the specialist privately first, then puts the caller through. |

</details>

### 🖥️ [Computer use agents](computer_use_agents)

Agents that work through real screens. Each is also tested with [things going wrong](computer_use_agents/WHAT_BROKE.md): sessions that expire, popups, slow pages and planted instructions. The one kind of failure they all stop at is a field renamed beyond recognition.

<details>
<summary><b>See all 15 demos</b></summary>

| Demo | Business problem it solves |
|---|---|
| [Invoice entry agent](computer_use_agents/invoice_entry_agent) | Vendor invoices arrive as PDFs and the finance portal has no API. Checks each invoice, keys the clean ones and asks before every submit. |
| [QA regression agent](computer_use_agents/qa_regression_agent) | Release checks are still manual checklists. Runs a plain-English checklist in a real browser and drafts bugs with steps and screenshots. |
| [Settlement reconciliation agent](computer_use_agents/settlement_recon_agent) | Gateway payouts and bank credits sit in two portals with no export. Collects both, matches them in code and lists the breaks. Read-only. |
| [Helpdesk + CRM agent](computer_use_agents/helpdesk_crm_agent) | Support staff copy customer context between two apps. Triages tickets by the team's written rules and drafts replies for approval. |
| [Legacy desktop agent](computer_use_agents/legacy_desktop_agent) | Claims get re-typed into a green-screen system. Works from pixels only, with approval before each registration. |
| [Supplier price monitor](computer_use_agents/supplier_price_monitor) | Distributors change web prices after the contract is signed. Checks two supplier portals against contract prices and drafts a query to each supplier. Read-only. |
| [Access provisioning agent](computer_use_agents/access_provisioning_agent) | Some software has no admin API, so leavers keep access for days. Handles joiners, movers and leavers in the admin screens. |
| [Compliance evidence collector](computer_use_agents/compliance_evidence_agent) | Security audits need proof from every admin console each quarter. Tests the settings and builds the evidence pack. |
| [CRM duplicate cleanup](computer_use_agents/crm_dedupe_agent) | Duplicate accounts split deal history. Finds them by rules and merges them in the CRM's own screen. |
| [Shipment exceptions agent](computer_use_agents/shipment_exceptions_agent) | Customers report late deliveries first. Tracks every open order across two carrier portals and says who has to act. |
| [Job posting agent](computer_use_agents/job_posting_agent) | Copying one opening into several job boards invites slips. Fills each board from the approved spec and checks the preview before a person publishes. |
| [Supplier certificate agent](computer_use_agents/supplier_certificate_agent) | A lapsed certificate can block a supplier from new orders. Uploads renewed documents to each customer portal and chases missing ones. |
| [Marketplace sync agent](computer_use_agents/marketplace_sync_agent) | Re-keying prices into seller portals invites costly slips. Keeps two marketplaces in step with the master list and holds suspicious prices. |
| [Payer claims agent](computer_use_agents/payer_claims_agent) | Unread insurance claims run past filing limits. Checks each claim on two insurer portals, works out the next step and sends the records they ask for. |
| [Utility bill agent](computer_use_agents/utility_bill_agent) | Chains download each store's bills by hand every month. Fetches them from two provider portals, flags spikes and late fees, and never pays. |

</details>

### 🧰 [Agent skills](agent_skills)

Folders in the open [Agent Skills](https://agentskills.io/specification) format that an agent loads on demand, usable in Claude Code.

<details>
<summary><b>See all 34 skills</b></summary>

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
| [KYC file review](agent_skills/skills/kyc-file-review) | Checks customer identity files for missing, expired or mismatched documents and owners who still need checks. |
| [Vendor onboarding checks](agent_skills/skills/vendor-onboarding-checks) | Validates a new Indian vendor's tax, bank and registration details, and catches duplicates before the vendor is created. |
| [Expense claim audit](agent_skills/skills/expense-claim-audit) | Checks expense claims against policy, including split and duplicate claims. |
| [Collections prioritiser](agent_skills/skills/collections-prioritiser) | Turns an unpaid-invoice list into a ranked worklist with the next reminder drafted for each customer. |
| [Customer health score](agent_skills/skills/customer-health-score) | Scores accounts from usage, support and relationship signals, and ranks the renewals at risk. |
| [Pipeline review](agent_skills/skills/pipeline-review) | Prepares the weekly sales forecast call and flags deals with weak or missing data. |
| [Workforce roster check](agent_skills/skills/workforce-roster-check) | Checks a shift roster against working-time rules, headcount and required skills. |
| [Cloud cost review](agent_skills/skills/cloud-cost-review) | Finds spend spikes and waste in a cloud bill and projects month-end cost by team. |
| [LLM cost and latency](agent_skills/skills/llm-cost-latency) | Shows what each AI feature costs per successful call and prices what-if changes. |
| [Data quality contract](agent_skills/skills/data-quality-contract) | Checks a dataset against its agreed rules and decides whether it can be published. |
| [Incident postmortem](agent_skills/skills/incident-postmortem) | Merges alerts, deploys and chat into one timeline and drafts a blameless postmortem. |
| [Release notes writer](agent_skills/skills/release-notes-writer) | Turns merged code changes into customer-facing notes and flags breaking changes with no migration step. |
| [SOC 2 evidence check](agent_skills/skills/soc2-evidence-check) | Checks audit evidence for gaps, late collection, self-approval and leavers who kept access. |
| [Sales commission calculator](agent_skills/skills/sales-commission-calc) | Works out commission per rep from deals and the pay plan, and lists what to fix before payroll. |
| [Demand forecast backtest](agent_skills/skills/demand-forecast-backtest) | Compares past forecasts with actual sales and ranks the products whose errors cost the most. |
| [RAG retrieval eval](agent_skills/skills/rag-retrieval-eval) | Measures whether an enterprise search finds the right documents, and compares two versions query by query. |
| [Access review](agent_skills/skills/access-review) | Finds leavers, unowned accounts and risky combinations of access in an entitlements export. |
| [Feedback theme coding](agent_skills/skills/feedback-theme-coding) | Turns open-text feedback into themes with reliable shares and shows which ones move customer scores. |
| [Supplier quote comparison](agent_skills/skills/rfq-bid-comparison) | Puts supplier quotes on one like-for-like cost, including packs, freight, currency and payment terms. |
| [GST input credit reconciliation](agent_skills/skills/gst-itc-reconciliation) | Matches purchases with what suppliers filed, so tax credit is claimed only where it is safe. |
| [Personal data check](agent_skills/skills/pii-exposure-check) | Finds personal data in a file before it goes to an AI model, a vendor or another team. |
| [Agent autonomy policy](agent_skills/skills/agent-autonomy-policy) | Teams argue over what an AI agent may do alone. Sets a level for each action from the cost of a mistake and the tested error rate. |
| [AI incident review](agent_skills/skills/ai-incident-review) | A bot told customers something was done when it was not. Finds those replies in the transcripts, groups them by cause and names the fix. |
| [AI build, buy or wait](agent_skills/skills/ai-build-buy-wait) | Build or buy gets argued with one number a side. Compares both, and waiting, on the same volume, costs and hard requirements. |

</details>

### 🧩 [Generative UI agents](generative_ui_agents)

Agents that answer with working screens instead of paragraphs, built on the [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) protocol. [Bank reconciliation](generative_ui_agents/bank_reconciliation_agent) updates its screen live while a long job runs. The [incident war room](generative_ui_agents/incident_war_room_agent) found the right cause in 6 of 6 held-out alert scenarios. Three demos also run as [MCP servers](generative_ui_agents#use-as-mcp-servers) that you can add to your own MCP client.

<details>
<summary><b>See all 26 demos</b></summary>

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
| [Fraud case review agent](generative_ui_agents/fraud_case_review_agent) | Fraud analysts need the reason behind every alert. Ranks cases, explains each score and requires a second person for high-risk releases. |
| [Contract review agent](generative_ui_agents/contract_review_agent) | Legal teams re-read the same vendor terms. Grades each clause against a buying playbook and builds the negotiation pack. |
| [Deal desk agent](generative_ui_agents/deal_desk_agent) | Discount approvals slow deals down. Builds a quote, shows who must approve it and offers structures that need less approval. |
| [Replenishment planner](generative_ui_agents/replenishment_planner_agent) | Order quantities are often guesses. Plans a warehouse's weekly orders and flags stock-out and excess risks. |
| [Shift roster agent](generative_ui_agents/shift_roster_agent) | One absence can break a week's roster. Repairs it with the fewest moves, within labour rules. |
| [Media mix planner](generative_ui_agents/media_mix_planner_agent) | Campaign budgets get split by habit. Splits spend by expected return and shows what a different split would cost. |
| [Onboarding plan agent](generative_ui_agents/onboarding_plan_agent) | New starters arrive before their laptop does. Plans every team's tasks back from day one and flags what can't finish in time. |
| [Access review agent](generative_ui_agents/access_review_agent) | Quarterly access reviews turn into rubber-stamping. Recommends keep or revoke with a reason for every item and blocks unsafe approvals. |
| [Field service dispatch](generative_ui_agents/field_service_dispatch_agent) | One sick call can break the day's job plan. Plans jobs by skill, shift and parts, then re-plans on the same screen. |
| [Travel request agent](generative_ui_agents/travel_request_agent) | Trips get rejected after booking for policy reasons. Marks each option against policy and shows who approves before anything is submitted. |
| [Quality deviation agent](generative_ui_agents/quality_deviation_agent) | A failed factory check needs fast containment. Traces the affected batches and plans the fix until the report can close. |
| [Bank reconciliation](generative_ui_agents/bank_reconciliation_agent) | Month-end matching runs for hours with no visibility. Updates one screen live; the controller can pause it, correct a rule in plain words and resume. |
| [Roadmap planner](generative_ui_agents/roadmap_planner_agent) | Saying yes to one feature quietly bumps another. Fits scored customer requests to team capacity and shows what each change pushes out. |
| [Vendor due diligence](generative_ui_agents/vendor_due_diligence_agent) | Vendor checks sit in ten different places. Gathers the evidence on one live screen and stops for a person on a possible sanctions match. |
| [Experiment readout](generative_ui_agents/experiment_readout_agent) | Teams ship on test results they read too early. Checks the experiment first, then recommends ship, keep running or stop on one screen. |
| [Privacy request desk](generative_ui_agents/privacy_request_agent) | Requests to see or delete personal data have legal deadlines. Shows what each system holds, what happens to it and why, for a person to approve. |
| [Policy answer desk](generative_ui_agents/policy_answer_agent) | Staff rely on last year's policy PDF. Quotes the current policy word for word, works out the person's own case and says when no policy covers it. |

</details>

### 🖼️ [Image and video agents](image_video_agents)

<details>
<summary><b>See all 17 demos</b></summary>

| Demo | Business problem it solves |
|---|---|
| [Process video to SOP](image_video_agents/process_video_to_sop) | Know-how lives in screen recordings. Writes a step-by-step procedure with screenshots and blurs personal data. |
| [Catalog image agent](image_video_agents/catalog_image_agent) | Marketplaces suppress listings over image rules. Checks and fixes product photos, and catches photos linked to the wrong product. |
| [Shelf audit agent](image_video_agents/shelf_audit_agent) | Empty slots and wrong price tags cost sales for days. Compares a shelf photo with the plan and writes the store's task list. |
| [Claim photo triage](image_video_agents/claim_photo_triage) | Small honest motor claims wait behind suspicious ones. Fast-tracks clean claims and refers reused or edited photos. |
| [Video ad compliance](image_video_agents/video_ad_compliance) | Fund and finance ads break rules in the small print. Checks each video for banned claims, missing footnotes and disclaimers that are too short or too small. |
| [Field inspection checker](image_video_agents/field_inspection_checker) | Technicians close jobs with missing or reused photos. Checks each job's photos against the job sheet, then accepts it, returns it or sends it to audit. |
| [Returns photo grader](image_video_agents/returns_grading_agent) | Online returns wait for manual inspection. Grades condition from a photo, then sets the refund and where the item goes next. |
| [Parcel label checker](image_video_agents/parcel_label_checker) | Wrong labels send parcels to the wrong place. Checks each label against the dispatch list before the carrier collects. |
| [Site safety video check](image_video_agents/site_safety_video) | Near misses go unseen in camera footage. Flags missing safety gear and people near forklifts, with every head pixelated. |
| [Dashboard screenshot QA](image_video_agents/dashboard_qa_agent) | Wrong numbers reach leadership in screenshots. Compares every figure and bar with the source data before it is sent. |
| [Architecture diagram reviewer](image_video_agents/architecture_diagram_reviewer) | Design risks hide in diagrams. Reads the picture into a graph and checks it for security and reliability gaps. |
| [UI accessibility audit](image_video_agents/ui_accessibility_audit) | Accessibility failures surface late. Measures contrast, tap targets and labels in a screenshot and gives the exact fix. |
| [Whiteboard to action items](image_video_agents/whiteboard_actions_agent) | Workshop actions stay on the board. Reads every note and turns it into tickets with owners and working-day dates. |
| [Packaging artwork proofing](image_video_agents/packaging_artwork_proofing) | A misprinted pack means a reprint or a recall. Checks each proof against the approved copy and finds changes nobody asked for. |
| [Packing-line downtime](image_video_agents/line_downtime_agent) | Short stops on a packing line rarely get logged. Finds every stop in camera footage, works out why and drafts the maintenance tickets. |
| [Solar drone inspection](image_video_agents/solar_drone_inspection) | Faulty solar panels hide in hours of thermal video. Names each faulty panel by row and position and drafts the work orders. |
| [Webinar publish check](image_video_agents/webinar_publish_check) | Recorded webinars can leak confidential slides and names. Cuts and crops what must not go out and renders a version that is ready to publish. |

</details>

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

### Install the skills

The agent skills install straight from GitHub as Claude Code plugins:

```bash
claude plugin marketplace add Omkar-55/enterprise-agent-lab
claude plugin install finance-skills@enterprise-agent-lab
```

The other bundles are `revenue-skills`, `operations-skills`, `product-ai-skills` and `compliance-skills`, or `enterprise-skills-all` for everything. [More on the skills](agent_skills#use-the-skills-in-claude-code).

### Use a live model

Copy the demo's `.env.example` to `.env` and add **one** key:

| Key | Default model |
|---|---|
| `DEEPSEEK_API_KEY` | `deepseek-flash` |
| `OPENROUTER_API_KEY` | `deepseek/deepseek-v4.1-flash`, or any OpenRouter model that supports what the demo needs |

The `computer_use_agents` demos also need `--planner deepseek` or `--planner openrouter` on the command. The skills run inside Claude Code; a key is only needed for their with-and-without-skill comparison. Some demos accept other providers too, and their READMEs say which.

To measure many demos at once, the [live run](tools/live_run) compares offline rules with a real model across all five themes, with a nine-run sample for computer use. It prints the cost before it starts and stops at a spending cap, $9 by default. On Dec 29 the estimate was about $4 to $8.50 at DeepSeek Flash prices, or $5 to $11.50 with the full computer use set. It hasn't been run against a real provider yet.

```bash
cp tools/live_run/.env.example tools/live_run/.env     # add one key
python tools/live_run/live_run.py --check              # says what's missing and what to type
python tools/live_run/live_run.py --estimate           # shows the plan and cost, makes no model calls
```

## How it's tested

[GitHub Actions](https://github.com/Omkar-55/enterprise-agent-lab/actions) runs a theme's offline tests whenever that theme changes, with no keys. Voice calls are graded on what the agent did, computer use agents work through mock apps in a real browser, skills are compared with saved correct outputs, every generated screen is validated, and image demos are scored against known answers.

Many demos also run harder or unseen cases. Their READMEs give the pass rate and list the known misses.

## What isn't proven yet

- **No demo has been run on a live model yet.** The model code is tested against stand-in models and mocked responses only. Offline mode uses rules, scripts or canned responses.
- **Offline scores measure the code around the model, not the model.** Quality, speed and cost with a real model are still to be measured. Cost figures in the READMEs are estimates from published prices.
- **Offline rules often miss wording they haven't seen.** On cases it hadn't seen, live agent assist passed 2 of 8 call replays, the warm handover desk 1 of 6 calls, and contract review read 0 of 6 clauses correctly. Closing that gap is the model's job, and it still has to be measured.
- **Voice quality is untested.** The tests use text. Accents, background noise and interruptions need real calls.
- **All data is synthetic**, and the business systems are mock apps. Targets in the "PM notes" are proposals, not results.

These are demos to learn from and build on, not production systems.

## License

[MIT](LICENSE)
