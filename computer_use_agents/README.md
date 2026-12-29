# Computer use agents

Agents that operate web applications through a real browser, for the back-office systems that
enterprises still run without usable APIs. Each demo ships its own mock application, so it runs end
to end on a laptop, with an offline mode that needs no API key.

| Demo | Job it does | Human in the loop | Status |
|---|---|---|---|
| [invoice_entry_agent](invoice_entry_agent) | Reads vendor invoice PDFs, checks them, keys clean ones into a legacy AP portal with no API | Approves every "Submit for payment" after a PDF-vs-portal diff | Working |
| [qa_regression_agent](qa_regression_agent) | Runs a plain-English regression checklist on a release candidate, files bugs with repro steps and screenshots | Approves each new bug; transactions on the app under test are always refused | Working |
| [settlement_recon_agent](settlement_recon_agent) | Collects payouts from a payment gateway dashboard and credits from a bank portal, reconciles them in code, lists breaks with next steps | Reads only; a person sends the drafted query to the gateway | Working |
| [helpdesk_crm_agent](helpdesk_crm_agent) | Triages support tickets using customer context from a CRM in a second tab, by the team's written rules, and drafts replies | Approves every customer reply; internal triage and notes run on their own | Working |
| [legacy_desktop_agent](legacy_desktop_agent) | Keys web-form insurance claims into a green-screen terminal from screenshots alone (no DOM, no API) | Approves every F10 register after a claim-vs-terminal diff | Working |
| [supplier_price_monitor](supplier_price_monitor) | Reads two distributor catalogs behind trade logins, checks every value against its page, compares with the contract price list, drafts supplier queries | Reads only; cart, order and quote actions are refused; a buyer sends the drafts | Working |
| [access_provisioning_agent](access_provisioning_agent) | Turns today's HR joiner, mover and leaver events into a plan from the access policy, carries it out in two SaaS admin consoles with no API, verifies the end state | Approves privileged roles and removals; anything outside the plan is refused at the click | Working |
| [compliance_evidence_agent](compliance_evidence_agent) | Reads security settings and user lists from two SaaS admin consoles, tests them against SOC 2 / ISO 27001 style controls, builds a hashed evidence pack | Reads only; remediation notes are drafts for the control owner | Working |
| [crm_dedupe_agent](crm_dedupe_agent) | Finds duplicate CRM accounts by readable rules (tax ID, domain + name, never two tax IDs) and merges them in the CRM's field-by-field merge screen | Approves every merge after a side-by-side diff; unplanned merges or field choices are refused | Working |
| [shipment_exceptions_agent](shipment_exceptions_agent) | Tracks every open order's waybill on two carrier portals (one page per shipment, and bulk), checks each status on its page, and sorts exceptions by who acts | Read-only: reschedule and change-address requests are refused; customer messages are drafts | Working |
| [job_posting_agent](job_posting_agent) | Maps one approved job spec onto two job boards' forms and limits, fills each board up to publish, and checks the board's own preview against the spec | Publishes only after the preview matches the spec field for field and a person approves; live postings checked after | Working |

Every web demo's README shows a GIF recorded from its scripted run. Set `CUA_RECORD=run.gif` on any run to record your own.

Common pattern across all of them: the model does the browser work, plain code does anything that must be
exact (maths, matching, totals), and a person approves anything that leaves the building.

## Shared harness: `cua_kit/`

The web demos drive a real browser through one small harness built on Anthropic's browser use toolset
(`browser_toolset_20260801`) and Playwright. The desktop demo uses the computer use toolset
(`computer_toolset_20260801`) on the same approval, audit and model-loop pieces.

| Module | Purpose |
|---|---|
| `driver.py` | Playwright driver: reads pages as an outline with element refs, clicks, fills forms, screenshots, multiple tabs, request interception, and `form_of` so a confirm hook can see what a submit would send |
| `approval.py` | Approval gate that recognises consequential clicks by what the element is, shows the approver a review packet |
| `policies.py` | URL allow-list checked before every navigation |
| `audit.py` | Append-only JSONL log of every action, approval and blocked request |
| `llm_agent.py` | Runs DeepSeek or any OpenRouter model (OpenAI-compatible tool calling) on the same driver and guardrails |
| `claude_agent.py` | Runs Claude on the native toolset with the Anthropic SDK tool runner |
| `scripted.py` | Offline planner that sends the same tool calls, for keyless runs, tests and a baseline |

Models: DeepSeek Flash by default (`DEEPSEEK_API_KEY`, or `deepseek/deepseek-v4.1-flash` via
`OPENROUTER_API_KEY`). Any OpenRouter model with tool calling works through `OPENROUTER_MODEL`.

```bash
cd computer_use_agents
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m pytest            # all demos, real Chromium, no API key
```
