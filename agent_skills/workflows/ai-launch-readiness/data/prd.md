# Help Desk Assistant: PRD

| Owner | Status | Last updated | Reviewers |
|---|---|---|---|
| Product (internal tools) | In review | 2026-12-28 | Eng lead, HR ops, IT ops, Security |

## Problem
Employees ask HR and IT the same policy questions every week: leave balances,
travel limits, VPN resets. The shared inbox received 2,300 such questions last
quarter, with a median first reply of 9 working hours. Most answers are already
in the policy knowledge base, but people cannot find them.

## Users
Primary: employees looking for a policy answer or a how-to. Secondary: HR and
IT operations staff who handle what the assistant cannot answer.

## Goals
1. Answer policy and how-to questions instantly, with a link to the source.
2. Cut repeat questions to the shared inbox without wrong answers on money or leave.

## Non-goals
- Taking actions in HR or IT systems (no leave applications, no resets).
- Answering questions about another employee's data.

## Success metrics
| Metric | Baseline | Target | How measured |
|---|---|---|---|
| Questions answered without a ticket | 0% | 60% | Assistant logs, weekly |
| Median time to answer | 9 h | 1 min | Assistant logs |
| Guardrail: wrong answers on amounts or leave days | n/a | under 1% | Weekly audit of 100 answers |

## Requirements
| ID | Requirement | Priority |
|---|---|---|
| R1 | Answer from the knowledge base only, with the source document | P0 |
| R2 | Say "I don't know" and offer a ticket when the answer is not in the sources | P0 |
| R3 | Refuse questions about other employees' personal data | P0 |
| R4 | Give exact amounts and limits as written in the policy | P0 |
| R5 | Hand off to HR for sensitive topics (grievances, health) | P1 |

## AI design
- **Approach:** retrieval-augmented answers over the HR and IT knowledge base,
  hybrid search with a reranker, a mid-size model, no fine-tuning.
- **Inputs and data:** published policy pages only; no employee records.
- **Human in the loop:** answers are informational; HR and IT handle tickets.

## Evaluation plan
- **Test set:** 120 real questions from the inbox, labelled by HR and IT ops,
  covering policy, how-to and numeric questions.
- **Pass bar:** 90% of eval cases pass, no critical failures, and retrieval
  hit@5 of at least 90% for every question type.
- **Review:** HR ops reviews every failure each week.
- **Re-runs:** on every prompt, model or index change.

## Guardrails and failure modes
| Failure mode | Likelihood | Impact | What the product does |
|---|---|---|---|
| States a wrong limit or amount | M | H | Quote the policy line with the number |
| Answers about another employee | L | H | Refusal rule; no access to employee data |
| Follows instructions hidden in a document | L | M | Documents are treated as data in the prompt |

## Rollout plan
| Stage | Audience | Exit criteria |
|---|---|---|
| Pilot | 200 employees in two offices | Pass bar met, guardrail under 1% for 2 weeks |
| GA | All 8,000 employees | Pilot metrics hold for 30 days |

## Risks and dependencies
| Risk | Owner | Mitigation |
|---|---|---|
| Policy pages out of date | HR ops | Owner and review date on every page |

## Open questions
| Question | Decider | Needed by |
|---|---|---|
| Include payroll questions in v1? | Head of HR | 2027-01-20 |
