# <Feature name>: PRD

| Owner | Status | Last updated | Reviewers |
|---|---|---|---|
| <PM> | Draft | <date> | <eng lead>, <design>, <risk/legal if AI touches money or personal data> |

## Problem
<Who has the problem, how often, what it costs today. One number of evidence beats three adjectives.>

## Users
<Primary user and the job they are hiring this for. Secondary users if any.>

## Goals
1. <Outcome, tied to a metric below>

## Non-goals
- <What this release will not do>

## Success metrics
| Metric | Baseline | Target | How measured |
|---|---|---|---|
| <primary metric> | <today> | <launch + 60 days> | <source> |
| <guardrail metric: must not get worse> | <today> | <limit> | <source> |

## Requirements
| ID | Requirement | Priority |
|---|---|---|
| R1 | <what the system must do> | P0 |

## AI design
- **Approach:** <prompting / RAG / fine-tune / agent with tools, and why>
- **Inputs and data:** <what the model sees; personal data handling>
- **Human in the loop:** <where a person approves or can override>

## Evaluation plan
- **Test set:** <N cases, from where, how labelled>
- **Pass bar:** <metric and threshold required to launch>
- **Review:** <who reviews failures, how often>
- **Re-runs:** <on every prompt/model change; production sampling cadence>

## Guardrails and failure modes
| Failure mode | Likelihood | Impact | What the product does |
|---|---|---|---|
| <hallucinated fact> | <H/M/L> | <H/M/L> | <fallback> |

## Rollout plan
| Stage | Audience | Exit criteria |
|---|---|---|
| Internal | <team> | <criteria> |
| Pilot | <n customers or % traffic> | <criteria> |
| GA | All | <criteria> |

Kill switch: <flag name, who can turn it off>.

## Risks and dependencies
| Risk | Owner | Mitigation |
|---|---|---|

## Open questions
| Question | Decider | Needed by |
|---|---|---|
