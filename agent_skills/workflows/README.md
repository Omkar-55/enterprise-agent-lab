# Workflows: skills chained into one job

Single skills answer single questions. Real jobs need several, and the value
is in joining their answers. Each folder here chains existing skills through
their scripts, as an agent would, and adds only the joining logic.

| Workflow | Skills it chains | The decision it produces |
|---|---|---|
| [weekly-payment-run](weekly-payment-run) | vendor-onboarding-checks, invoice-three-way-match | Pay, pay after bank checks, hold, block or schedule per invoice, with MSME legal due dates |
| [account-review](account-review) | collections-prioritiser, customer-health-score | One owner and next step per account: joint save with finance, save play, collect first, expand |
| [audit-readiness](audit-readiness) | soc2-evidence-check, access-review | One fix list before SOC 2 fieldwork: evidence gaps, live access problems, and leavers missing from the offboarding log |
| [ai-launch-readiness](ai-launch-readiness) | prd-launch-brief, eval-case-writer, rag-retrieval-eval, llm-cost-latency | Go, go with conditions, or no go for an AI feature leaving pilot, with the evidence, fix and owner per gate |

All run offline on synthetic data, and `tests/test_workflows.py` checks
their decisions.
