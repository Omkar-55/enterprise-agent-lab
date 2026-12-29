# Dispute Copilot: PRD

| Owner | Status | Last updated | Reviewers |
|---|---|---|---|
| Product (payments) | In review | 2026-12-27 | Eng lead, Design, Risk, Legal |

Problem
-------
Merchants on a payments platform lose chargeback disputes they could win. Today
a merchant gets a dispute email, has 7 days to respond, and must assemble
invoices, delivery proof and customer chats by hand. In a sample of 1,200
disputes last quarter, 38% got no response before the deadline and the win rate
on responded disputes was 41%. Each lost dispute costs the merchant the order
value plus a fee.

Users
-----
Primary: the finance or operations person at a small or mid-size online
merchant who handles disputes alongside other work. Secondary: our disputes
operations team, who review escalated cases.

Goals
-----
1. More disputes answered before the deadline (response rate metric).
2. Higher win rate on answered disputes, without more manual work per case.

Non-goals
---------
- Fighting disputes automatically without the merchant's approval.
- Fraud scoring at checkout; another team owns that.
- Disputes on card networks outside India in this release.

Success metrics
---------------
| Metric | Baseline | Target | How measured |
|---|---|---|---|
| Disputes responded before deadline | 62% | 85% | Disputes service, weekly |
| Win rate on responded disputes | 41% | 50% | Network outcome feed, 90-day lag |
| Median merchant time per response | 35 min | 10 min | Session analytics |
| Guardrail: evidence packs with a wrong document attached | n/a | under 1% | Weekly human audit of 200 packs |

Requirements
------------
| ID | Requirement | Priority |
|---|---|---|
| R1 | Draft an evidence pack per dispute from order, delivery and chat data | P0 |
| R2 | Merchant reviews and approves every pack before submission | P0 |
| R3 | Explain which network reason code the pack answers | P1 |
| R4 | Remind the merchant 48 hours before the deadline | P1 |
| R5 | Suggest accepting the dispute when evidence is too weak to win | P2 |

AI design
---------
- **Approach:** an agent with read-only tools for orders, shipping and support
  chats; a reason-code playbook as retrieved context; no fine-tuning in v1.
- **Inputs and data:** order and delivery records the merchant already shares
  with us. Card numbers are masked before the model sees anything.
- **Human in the loop:** nothing is submitted without the merchant's click.

Evaluation plan
---------------
- **Test set:** 400 past disputes with known outcomes, stratified by reason
  code and merchant category, labelled by two disputes analysts.
- **Pass bar:** pack completeness of at least 90% against the analyst checklist,
  and a wrong-document rate under 1%, before the pilot starts.
- **Review:** the disputes ops lead reviews every failure in the weekly eval
  run with an annotator.
- **Re-runs:** on every prompt or model change in CI, plus a weekly sample of
  200 production packs.

Guardrails and failure modes
----------------------------
| Failure mode | Likelihood | Impact | What the product does |
|---|---|---|---|
| Attaches another customer's document | L | H | Hard filter on order ID; audit sample |
| Invents a delivery date | M | H | Dates only from tool results; shown with source |
| Misreads the reason code | M | M | Reason code shown for merchant to confirm |
| Merchant approves without reading | M | M | Highlight fields the model was unsure of |

Rollout plan
------------
| Stage | Audience | Exit criteria |
|---|---|---|
| Internal | Disputes ops team on real cases, shadow mode | Pass bar met on 2 consecutive weeks |
| Pilot | 50 merchants, about 5% of dispute volume | Response rate +10 points, no H-severity incident |
| GA | All eligible merchants | Pilot metrics hold for 30 days |

Kill switch: feature flag `dispute_copilot_enabled`, owned by the disputes ops
lead and the on-call engineer; turning it off falls back to the manual flow.

Risks and dependencies
----------------------
| Risk | Owner | Mitigation |
|---|---|---|
| Delivery data missing for some couriers | Eng lead | Ask merchant to upload proof |
| Network rules change mid-pilot | Risk | Playbook versioned, reviewed monthly |

Open questions
--------------
| Question | Decider | Needed by |
|---|---|---|
| Charge for it, or bundle with the dispute plan? | Head of product | 2027-01-31 |
| Store generated packs for 7 years for audit? | Legal | 2027-01-15 |
