# Computer use agents

Agents that do back-office work in web applications and old terminals that have no usable API, the way a
person would: through the screen. Each demo ships its own mock application, so it runs end to end on a
laptop in about a minute, with no API key. A person approves anything that pays, sends or changes another
system.

## Start here: three demos

**1. [Invoice entry into an AP portal](invoice_entry_agent).** Reads vendor invoice PDFs, checks the
arithmetic and the PO in code, keys the clean ones into a legacy accounts payable portal, and stops for a
person's yes at every "Submit for payment". If the session dies at Submit, it checks the register before
it would ever post twice. Recovered 10 of 11 injected failures ([report](invoice_entry_agent/docs/fault_report.md)).

![Invoice entry agent keying an invoice](invoice_entry_agent/docs/run.gif)

**2. [Joiners, movers and leavers in two SaaS admin consoles](access_provisioning_agent).** Turns today's HR
events into an access plan from a role policy, carries it out in two admin consoles with no SCIM or API, and
checks the end state. Anything outside the plan is refused at the click, so a note asking for admin rights
goes nowhere. Recovered 9 of 10 injected failures ([report](access_provisioning_agent/docs/fault_report.md)).

![Access provisioning agent working in two admin consoles](access_provisioning_agent/docs/run.gif)

**3. [Insurance claims keyed into a green-screen terminal](legacy_desktop_agent).** Works from screenshots
alone, with no page structure to read: fills a 5250-style claim screen field by field, compares it with the
claim before pressing F10, and handles "system busy" and a dropped session. Recovered 5 of 6 injected
failures ([report](legacy_desktop_agent/docs/fault_report.md)).

![Claims terminal agent registering a claim](legacy_desktop_agent/docs/claim_registration.gif)

```bash
cd computer_use_agents
python -m pip install -r requirements.txt && python -m playwright install chromium
python -m invoice_entry_agent.run                 # you approve each posting
python -m access_provisioning_agent.run
python -m legacy_desktop_agent.run
```

## What's been tested, and what hasn't

- **Failures.** All 16 demos have been run under planted failures: changed layouts, sessions that end mid-task,
  notices over the page, slow pages and text written to steer an AI agent. 151 of 167 recovered.
  [What broke when we broke the page](WHAT_BROKE.md) covers what failed, the duplicate-submission finding and
  the fixes.
- **Hidden instructions.** Text a person can't see (tiny, off the page, white on white) is left out of what
  the model reads, and lines that talk to an AI agent are flagged as page content. Before the fix, 6 of 7
  hiding tricks reached the model ([report](cua_kit/docs/injection_report.md)).
- **Not yet:** no demo has run on a real model. The numbers above are for the offline planner and the
  shared harness. A cheap first live run is set up (below).

## All demos

| Demo | Job it does | Human in the loop | Status |
|---|---|---|---|
| [invoice_entry_agent](invoice_entry_agent) | Reads vendor invoice PDFs, checks them, keys clean ones into a legacy AP portal with no API | Approves every "Submit for payment" after a PDF-vs-portal diff | Working |
| [qa_regression_agent](qa_regression_agent) | Runs a plain-English regression checklist on a release candidate, files bugs with repro steps and screenshots | Approves each new bug; transactions on the app under test are always refused; recovered 7 of 8 injected failures | Working |
| [settlement_recon_agent](settlement_recon_agent) | Collects payouts from a payment gateway dashboard and credits from a bank portal, reconciles them in code, lists breaks with next steps | Reads only; a person sends the drafted query to the gateway; recovered 9 of 10 injected failures | Working |
| [helpdesk_crm_agent](helpdesk_crm_agent) | Triages support tickets using customer context from a CRM in a second tab, by the team's written rules, and drafts replies | Approves every customer reply; internal triage and notes run on their own; recovered 11 of 12 injected failures | Working |
| [legacy_desktop_agent](legacy_desktop_agent) | Keys web-form insurance claims into a green-screen terminal from screenshots alone (no DOM, no API) | Approves every F10 register after a claim-vs-terminal diff; recovered 5 of 6 injected failures | Working |
| [supplier_price_monitor](supplier_price_monitor) | Reads two distributor catalogs behind trade logins, checks every value against its page, compares with the contract price list, drafts supplier queries | Reads only; cart, order and quote actions are refused; a buyer sends the drafts | Working |
| [access_provisioning_agent](access_provisioning_agent) | Turns today's HR joiner, mover and leaver events into a plan from the access policy, carries it out in two SaaS admin consoles with no API, verifies the end state | Approves privileged roles and removals; anything outside the plan is refused at the click | Working |
| [compliance_evidence_agent](compliance_evidence_agent) | Reads security settings and user lists from two SaaS admin consoles, tests them against SOC 2 / ISO 27001 style controls, builds a hashed evidence pack | Reads only; remediation notes are drafts for the control owner; recovered 9 of 10 injected failures | Working |
| [crm_dedupe_agent](crm_dedupe_agent) | Finds duplicate CRM accounts by readable rules (tax ID, domain + name, never two tax IDs) and merges them in the CRM's field-by-field merge screen | Approves every merge after a side-by-side diff; unplanned merges or field choices are refused; recovered 11 of 12 injected failures | Working |
| [shipment_exceptions_agent](shipment_exceptions_agent) | Tracks every open order's waybill on two carrier portals (one page per shipment, and bulk), checks each status on its page, and sorts exceptions by who acts | Read-only: reschedule and change-address requests are refused; customer messages are drafts; recovered 9 of 10 injected failures | Working |
| [job_posting_agent](job_posting_agent) | Maps one approved job spec onto two job boards' forms and limits, fills each board up to publish, and checks the board's own preview against the spec | Publishes only after the preview matches the spec field for field and a person approves; live postings checked after; recovered 11 of 12 injected failures | Working |
| [supplier_certificate_agent](supplier_certificate_agent) | Uploads renewed ISO, insurance and REACH certificates to two customers' supplier portals, holds a renewal for the wrong legal entity and chases a missing one | Each submission only after the portal's review page matches the plan and a person approves; the file on record is checked byte for byte; uploads confined to the planned files; recovered 11 of 12 injected failures | Working |
| [marketplace_sync_agent](marketplace_sync_agent) | Keeps price, stock and status on two marketplace seller portals in step with the ERP export: an inline grid on one, edit pages on the other | Every save checked against the plan; moves over 15% and delistings need a person's yes; a price below the floor is held as a data error; recovered 11 of 12 injected failures | Working |
| [payer_claims_agent](payer_claims_agent) | Checks every claim on a clinic's worklist on two health insurers' provider portals, turns status and reason codes into next steps, and sends the treatment notes a payer asked for | Each records send needs a person's yes and only the planned file can be attached; appeals and disputes are drafts; recovered 11 of 12 injected failures | Working |
| [utility_bill_agent](utility_bill_agent) | Downloads every store's monthly electricity and broadband bills from two provider portals, reads each PDF and batches the clean ones for accounts payable | Never pays: a read-only gate refuses Pay now and autopay; files matched to accounts by what they say; spikes, estimated reads and arrears go to a person; recovered 10 of 11 injected failures | Working |
| [vendor_screening_agent](vendor_screening_agent) | Checks every new supplier on a company registry, the GST portal and a sanctions and watchlist search (vendor and each director), with a screenshot of every page | The model only finds pages: the harness reads the fields and code decides clear, hold, review or reject; a skipped check is never clear; recovered 8 of 9 injected failures | Working |

Every web demo's README shows a GIF recorded from its scripted run. Set `CUA_RECORD=run.gif` on any run to record your own.

Common pattern across all of them: the model does the browser work, plain code does anything that must be
exact (maths, matching, totals), and a person approves anything that leaves the building.

## Before the first live model run

No demo has run on a real model yet: this workspace can't reach DeepSeek or OpenRouter. To keep that
first run cheap and its results readable, the model client was tested and trimmed first, all offline.

- **Tested through the real client.** A stand-in model on a local port answers in the OpenAI format, and
  the DeepSeek planner reaches it through `LLM_BASE_URL`, as a live run would. Tests in
  [invoice_entry_agent/tests/test_planner_over_http.py](invoice_entry_agent/tests/test_planner_over_http.py)
  cover a full batch from the command line, four kinds of broken tool call (each gets an error and the
  run recovers), the same action repeated (a warning at three, a stop at five, nothing submitted) and a
  model that obeys text planted in the page (the URL policy refuses the link it was given, and the
  portal's duplicate check refuses the second submission it was talked into).
- **Fewer tokens per step.** Each model call re-sends the whole conversation. Cutting old page reads to
  a line, keeping only a fresh screenshot and capping one result at 6,000 characters took a 22-call
  invoice run from about 4,960 to about 3,130 input tokens a call (37% fewer), with the same result.
  The numbers, call by call, are in [invoice_entry_agent/docs/token_budget.md](invoice_entry_agent/docs/token_budget.md).
  `LLM_TRIM=0` turns the cuts off. Whether a real model reasons as well with the shorter history is what
  the first run checks.
- **A step cap.** `LLM_MAX_STEPS` caps every agent run, so a confused model costs a bounded amount.

The cheap first run: invoice entry, access provisioning and the supplier price monitor, each once without faults and under two failures picked to test a
model (planted text, a lost session around a submit, a changed page), nine runs in all.

```bash
python -m cua_kit.first_model_run --estimate            # about $0.53 to $1.26 at DeepSeek Flash list prices
python -m cua_kit.first_model_run --planner deepseek    # needs DEEPSEEK_API_KEY; writes docs/fault_report_sample_model.md
```

## Shared harness: `cua_kit/`

The web demos drive a real browser through one small harness built on Anthropic's browser use toolset
(`browser_toolset_20260801`) and Playwright. The desktop demo uses the computer use toolset
(`computer_toolset_20260801`) on the same approval, audit and model-loop pieces.

| Module | Purpose |
|---|---|
| `driver.py` | Playwright driver: reads pages as an outline with element refs, clicks, fills forms, screenshots, multiple tabs, request interception, file uploads confined by a file policy, downloads limited by type and size with a sha256 each, renewing an expired session for the model, and `form_of` so a confirm hook can see what a submit would send |
| `approval.py` | Approval gate that recognises consequential clicks by what the element is, shows the approver a review packet |
| `policies.py` | URL allow-list checked before every navigation |
| `audit.py` | Append-only JSONL log of every action, approval and blocked request |
| `llm_agent.py` | Runs DeepSeek or any OpenRouter model (OpenAI-compatible tool calling) on the same driver and guardrails. Cuts old page reads and screenshots from what each step re-sends, answers broken tool calls with an error, and stops an action that keeps giving the same result |
| `standin_model.py` | A stand-in model on a local port that speaks the OpenAI chat format, so the planner is tested through the real client |
| `first_model_run.py` | A cheap first live run: nine runs across the three featured demos, with a step cap and a cost estimate first |
| `claude_agent.py` | Runs Claude on the native toolset with the Anthropic SDK tool runner |
| `scripted.py` | Offline planner that sends the same tool calls, for keyless runs, tests and a baseline; it dismisses notices, waits for slow pages and heals reworded labels. `submit_once` runs a step that changes another system and, if the session ran out during it, looks the result up before any redo |
| `faults.py`, `fault_eval.py` | Failure injection for the mock apps (layout, session timeout, popup, slow page, planted text) and the eval that measures recovery |

Models: DeepSeek Flash by default (`DEEPSEEK_API_KEY`, or `deepseek/deepseek-v4.1-flash` via
`OPENROUTER_API_KEY`). Any OpenRouter model with tool calling works through `OPENROUTER_MODEL`.

```bash
cd computer_use_agents
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m pytest            # all demos, real Chromium, no API key
```
