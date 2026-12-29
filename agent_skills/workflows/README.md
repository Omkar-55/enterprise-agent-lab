# Workflows: skills chained into one job

Single skills answer single questions. Real jobs need several, and the value
is in joining their answers. Each folder here chains existing skills through
their scripts, as an agent would, and adds only the joining logic.

| Workflow | Skills it chains | The decision it produces |
|---|---|---|
| [weekly-payment-run](weekly-payment-run) | vendor-onboarding-checks, invoice-three-way-match | Pay, pay after bank checks, hold, block or schedule per invoice, with MSME legal due dates |
| [account-review](account-review) | collections-prioritiser, customer-health-score | One owner and next step per account: joint save with finance, save play, collect first, expand |
| [audit-readiness](audit-readiness) | soc2-evidence-check, access-review | One fix list before SOC 2 fieldwork: evidence gaps, live access problems, and leavers missing from the offboarding log |
| [sales-quarter-close](sales-quarter-close) | pipeline-review, sales-commission-calc | The commission accrual range (booked, if commit closes, if best case closes) and the part riding on commit deals with hygiene flags |
| [outage-follow-up](outage-follow-up) | incident-postmortem, support-ticket-triage, customer-health-score | SLA credit per affected account, counting earlier downtime this month, and who gets a call before renewal |
| [ai-launch-readiness](ai-launch-readiness) | prd-launch-brief, eval-case-writer, rag-retrieval-eval, llm-cost-latency | Go, go with conditions, or no go for an AI feature leaving pilot, with the evidence, fix and owner per gate |
| [agent-rollout-review](agent-rollout-review) | agent-autonomy-policy, ai-incident-review, ai-build-buy-wait | Whether a piloted AI agent goes to every customer: each action's level after the pilot's findings, the fixes to land first, and build, buy or wait on the quality the pilot measured |

All run offline on synthetic data, and `tests/test_workflows.py` checks
their decisions.
