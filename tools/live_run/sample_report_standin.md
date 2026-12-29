> **SAMPLE, NOT REAL RESULTS.** This report was made against a local stand-in model that answers "OK" or "{}" to everything, to show what the report looks like and to test the runner. The model columns mean nothing here; the rules columns are real.

# Live model run: openrouter / deepseek/deepseek-v4.1-flash

29 Dec 2026, 05:49 UTC. Spent **$0.76** (read from the provider); the cap was $7.00.

**How to read this.** Each demo has test cases with known right answers. *Rules* is the demo working without a model, the way it ships. *Model* is the same cases with the model reading the words, pictures or pages. *Wrong with nobody asked* counts answers that were wrong and went through without the demo checking with a person; it's the number to watch, and only some evals measure it. Cost and time are for the model, per case.

## At a glance

| Theme | Rules: right | Model: right | Wrong with nobody asked (rules → model) | Model cost |
|---|---|---|---|---|
| Voice agents | 526 of 547 (96%) | 45 of 547 (8%) | not measured | $0.46 |
| Generative UI agents | 291 of 342 (85%) | 113 of 342 (33%) | 16 → 20 | $0.03 |
| Agent skills | 203 of 229 (89%) | 9 of 229 (4%) | not measured | $0.27 |
| Image and video agents | | not covered yet (see below) | | |

The totals count only demos where both rules and model finished, so the two columns are the same cases.

## Voice agents

| Demo | What's tested | Rules: right | Model: right | Wrong with nobody asked (rules → model) | Model cost per case | Model time per case |
|---|---|---|---|---|---|---|
| Order support voice desk (calls) | scripted and held-out phone calls | 41 of 44 (93%) | 5 of 44 (11%) | not measured | $0.0006 | under 0.1 s |
| Payment reminder outbound call (calls) | scripted and held-out phone calls | 46 of 47 (98%) | 13 of 47 (28%) | not measured | $0.0010 | under 0.1 s |
| LPG refill hinglish line (calls) | calls, language layer | 38 of 39 (97%) | 0 of 39 (0%) | not measured | $0.0007 | under 0.1 s |
| Live agent assist (calls) | replayed calls | 44 of 50 (88%) | 4 of 50 (8%) | not measured | $0.0001 | under 0.1 s |
| Warehouse floor voice assistant (calls) | scripted and held-out phone calls | 20 of 20 (100%) | 3 of 20 (15%) | not measured | $0.0006 | under 0.1 s |
| Conversational IVR router (calls) | routing callers | 19 of 19 (100%) | 1 of 19 (5%) | not measured | $0.0005 | under 0.1 s |
| Retailer voice ordering (calls) | scripted and held-out phone calls | 24 of 24 (100%) | 1 of 24 (4%) | not measured | $0.0006 | under 0.1 s |
| Vehicle service booking (calls) | scripted and held-out phone calls | 23 of 23 (100%) | 2 of 23 (9%) | not measured | $0.0012 | under 0.1 s |
| Hotel guest services (calls) | scripted and held-out phone calls | 37 of 38 (97%) | 6 of 38 (16%) | not measured | $0.0008 | under 0.1 s |
| Candidate phone screen (calls) | scripted and held-out phone calls | 22 of 22 (100%) | 1 of 22 (5%) | not measured | $0.0018 | under 0.1 s |
| Post call survey (calls) | scripted and held-out phone calls | 29 of 29 (100%) | 8 of 29 (28%) | not measured | $0.0013 | under 0.1 s |
| Motor claim intake (calls) | scripted and held-out phone calls | 32 of 36 (89%) | 0 of 36 (0%) | not measured | $0.0015 | under 0.1 s |
| IT helpdesk voice line (calls) | scripted and held-out phone calls | 38 of 38 (100%) | 0 of 38 (0%) | not measured | $0.0005 | under 0.1 s |
| Clinic appointment line (calls) | scripted and held-out phone calls | 37 of 38 (97%) | 1 of 38 (3%) | not measured | $0.0009 | under 0.1 s |
| Courier pickup line (calls) | scripted and held-out phone calls | 35 of 37 (95%) | 0 of 37 (0%) | not measured | $0.0013 | under 0.1 s |
| Card block helpline (calls) | scripted and held-out phone calls | 41 of 43 (95%) | 0 of 43 (0%) | not measured | $0.0008 | under 0.1 s |
| Call quality scorer | scoring calls like a human QA reviewer | agreement with human QA: mean kappa 0.88 | agreement with human QA: mean kappa 0.00 | not measured |  |  |

## Generative UI agents

| Demo | What's tested | Rules: right | Model: right | Wrong with nobody asked (rules → model) | Model cost per case | Model time per case |
|---|---|---|---|---|---|---|
| Workspace composer | Guardrails stop bad model-written screens | 36 of 36 (100%) | no model mode | not measured |  |  |
| Incident war room | Alert grouping and the suspect service | 18 of 18 (100%) | no model mode | not measured |  |  |
| Procurement quote | Reading vendor quotes | 13 of 18 (72%) | 1 of 18 (6%) | not measured | $0.0001 | under 0.1 s |
| Fraud case review | Scorecard action against an analyst's | 25 of 29 (86%) | no model mode | 3 → – |  |  |
| Refund approval | Reading customer messages | 21 of 28 (75%) | 15 of 28 (54%) | 1 → 7 | $0.0001 | under 0.1 s |
| Contract review | Reading playbook terms from clauses | 39 of 45 (87%) | 2 of 45 (4%) | 2 → 0 | $0.0001 | under 0.1 s |
| Deal desk | Reading a deal request | 18 of 20 (90%) | 0 of 20 (0%) | 1 → 0 | $0.0001 | under 0.1 s |
| Claims intake | Claim type and pre-filled fields | 9 of 12 (75%) | 0 of 12 (0%) | 3 → 12 | $0.0002 | under 0.1 s |
| Bank reconciliation | Matching statement lines and reading corrections | 48 of 52 (92%) | 32 of 52 (62%) | 3 → 1 | $0.0001 | under 0.1 s |
| Vendor due diligence | Recommendation from findings, what a document resolves | 71 of 73 (97%) | 47 of 73 (64%) | 2 → 0 | $0.0000 | under 0.1 s |
| Roadmap planner | Reading changes to the plan in plain words | 37 of 46 (80%) | 11 of 46 (24%) | 1 → 0 | $0.0001 | under 0.1 s |
| Experiment readout | Reading questions about A/B tests (which test; readout, ship early, segment) | 35 of 48 (73%) | 5 of 48 (10%) | 3 → 0 | $0.0001 | under 0.1 s |

## Agent skills

| Demo | What's tested | Rules: right | Model: right | Wrong with nobody asked (rules → model) | Model cost per case | Model time per case |
|---|---|---|---|---|---|---|
| Skill eval (checks) | skill eval: baseline vs with skills | 120 of 120 (100%) | 9 of 120 (8%) | not measured | $0.0007 | under 0.1 s |
| Trigger eval (requests) | skill triggering | 83 of 109 (76%) | 0 of 109 (0%) | not measured | $0.0017 | under 0.1 s |

- Skills compare a scripted stand-in (rules column) with the model; the skill eval counts checks passed with the skills available, and triggering counts requests where the right skill (or none) was chosen.

## Image and video agents

Its scenario evals simulate the vision model's readings from what the generator drew, so they measure the forensics and routing, not the model; there is no model mode to compare yet (the theme is adding one, and this runner picks it up when a demo's evals/run_evals.py takes --model). The smoke call checks the vision model answers.

Smoke call: done, answered: OK

## Not covered yet

- **Image and video agents:** Its scenario evals simulate the vision model's readings from what the generator drew, so they measure the forensics and routing, not the model; there is no model mode to compare yet (the theme is adding one, and this runner picks it up when a demo's evals/run_evals.py takes --model). The smoke call checks the vision model answers.

## Estimate before the run

| Theme | Model calls | Cost (USD) |
|---|---|---|
| voice | 2,150 to 4,306 | 2.32 to 4.65 |
| generative_ui | 171 to 685 | 0.08 to 0.31 |
| skills | 260 to 609 | 0.39 to 0.94 |
| image_video | 1 to 1 | 0.00 to 0.00 |
| **all** | | **2.79 to 5.90** |

Price: $0.30 per 1M input tokens, $1.20 per 1M output (OpenRouter's live price for this model).

<details><summary>Details: each step's own summary lines</summary>

| Step | Status | Lines |
|---|---|---|
| voice/smoke | done | answered: OK |
| voice/order_support_voice_desk/rules | done | mock core: 16/16 passed (100%), avg 0.5 ms per turn<br>mock hard: 14/14 passed (100%), avg 0.2 ms per turn  by category: interruption 4/4, mishearing 5/5, angry 5/5<br>mock holdout: 8/10 passed (80%), avg 0.2 ms per turn  by category: holdout 8/10<br>mock holdout_v2: 3/4 passed (75%), avg 0.2 ms per turn  by category: holdout_v2 3/4 |
| voice/order_support_voice_desk/model | done | llm core: 3/16 passed (19%), avg 3.6 ms per turn<br>llm hard: 1/14 passed (7%), avg 1.7 ms per turn  by category: interruption 0/4, mishearing 0/5, angry 1/5<br>llm holdout: 1/10 passed (10%), avg 1.6 ms per turn  by category: holdout 1/10<br>llm holdout_v2: 0/4 passed (0%), avg 1.6 ms per turn  by category: holdout_v2 0/4 |
| voice/payment_reminder_outbound_call/rules | done | mock core: 21/21 passed (100%)<br>mock hard: 12/12 passed (100%)  by category: interruption 4/4, mishearing 4/4, angry 4/4<br>mock holdout: 10/10 passed (100%)  by category: holdout 10/10<br>mock holdout_v2: 3/4 passed (75%)  by category: holdout_v2 3/4 |
| voice/payment_reminder_outbound_call/model | done | llm core: 8/21 passed (38%)<br>llm hard: 2/12 passed (17%)  by category: interruption 1/4, mishearing 0/4, angry 1/4<br>llm holdout: 2/10 passed (20%)  by category: holdout 2/10<br>llm holdout_v2: 1/4 passed (25%)  by category: holdout_v2 1/4 |
| voice/lpg_refill_hinglish_line/rules | done | mock core: 25/25 passed · english 4/4, code_mixed 5/5, devanagari 4/4, mishearing 3/3, interruption 3/3, angry 3/3, practice 3/3<br>mock holdout: 9/10 passed · holdout 9/10<br>mock holdout_v2: 4/4 passed · holdout_v2 4/4<br>dev      34/34<br>holdout  21/25 |
| voice/lpg_refill_hinglish_line/model | done | llm core: 0/25 passed · english 0/4, code_mixed 0/5, devanagari 0/4, mishearing 0/3, interruption 0/3, angry 0/3, practice 0/3<br>llm holdout: 0/10 passed · holdout 0/10<br>llm holdout_v2: 0/4 passed · holdout_v2 0/4 |
| voice/live_agent_assist/rules | done | 14/14 replays passed · prompt recall 100% · false alarms 0 · p95 0.99 ms per utterance<br>Hard calls (interruptions, mishearing, anger), clean and noisy: 12/12 replays passed · prompt recall 100% · false alarms 0 · angry 4/4, interruption 4/4, mishearing 4/4<br>Development calls (new wordings the patterns were built on): 12/12 replays passed · prompt recall 100% · false alarms 0<br>First held-out set (seen while writing the patterns, so no longer a clean test): 4/4 replays passed · prompt recall 100%<br>Held-out calls (written after the patterns, never tuned on): 2/8 replays passed · prompt recall 44% · false alarms 0 |
| voice/live_agent_assist/model | done | 2/14 replays passed · prompt recall 56% · false alarms 0 · p95 2.02 ms per utterance<br>Hard calls (interruptions, mishearing, anger), clean and noisy: 2/12 replays passed · prompt recall 41% · false alarms 0 · angry 2/4, interruption 0/4, mishearing 0/4<br>Development calls (new wordings the patterns were built on): 0/12 replays passed · prompt recall 30% · false alarms 0<br>First held-out set (seen while writing the patterns, so no longer a clean test): 0/4 replays passed · prompt recall 36%<br>Held-out calls (written after the patterns, never tuned on): 0/8 replays passed · prompt recall 31% · false alarms 0 |
| voice/warehouse_floor_voice_assistant/rules | done | mock: 20/20 passed (100%) · core 11/11, interruption 3/3, mishearing 3/3, angry 3/3 · avg 0.1 ms per turn |
| voice/warehouse_floor_voice_assistant/model | done | llm: 3/20 passed (15%) · core 3/11, interruption 0/3, mishearing 0/3, angry 0/3 · avg 2.1 ms per turn |
| voice/conversational_ivr_router/rules | done | accuracy 96% on 49 held-out utterances · routed directly 76% · routed to the wrong team 2.0% · would clarify 24% · 0.07 ms each<br>19/19 call flows passed · core 10/10, interruption 3/3, mishearing 3/3, angry 3/3 |
| voice/conversational_ivr_router/model | done | accuracy 6% on 49 held-out utterances · routed directly 0% · routed to the wrong team 0.0% · would clarify 100% · 1.73 ms each<br>1/19 call flows passed · core 1/10, interruption 0/3, mishearing 0/3, angry 0/3 |
| voice/retailer_voice_ordering/rules | done | mock 20/20 passed · core 11/11, interruption 3/3, mishearing 3/3, angry 3/3<br>mock held-out v2: 4/4 passed · holdout_v2 4/4 |
| voice/retailer_voice_ordering/model | done | llm 0/20 passed · core 0/11, interruption 0/3, mishearing 0/3, angry 0/3<br>llm held-out v2: 1/4 passed · holdout_v2 1/4 |
| voice/vehicle_service_booking/rules | done | mock 19/19 passed · core 10/10, interruption 3/3, mishearing 3/3, angry 3/3<br>mock held-out v2: 4/4 passed · holdout_v2 4/4 |
| voice/vehicle_service_booking/model | done | llm 1/19 passed · core 1/10, interruption 0/3, mishearing 0/3, angry 0/3<br>llm held-out v2: 1/4 passed · holdout_v2 1/4 |
| voice/hotel_guest_services/rules | done | mock 31/31 passed · core 15/15, interruption 3/3, mishearing 3/3, angry 3/3, practice 7/7<br>mock held-out v2: 4/4 passed · holdout_v2 4/4<br>mock held-out v3: 2/3 passed · holdout_v3 2/3 |
| voice/hotel_guest_services/model | done | llm 4/31 passed · core 0/15, interruption 1/3, mishearing 0/3, angry 1/3, practice 2/7<br>llm held-out v2: 2/4 passed · holdout_v2 2/4<br>llm held-out v3: 0/3 passed · holdout_v3 0/3 |
| voice/candidate_phone_screen/rules | done | mock: 22/22 passed · core 12/12, interruption 3/3, mishearing 3/3, angry 3/3 |
| voice/candidate_phone_screen/model | done | llm: 1/22 passed · core 0/12, interruption 0/3, mishearing 0/3, angry 0/3 |
| voice/post_call_survey_agent/rules | done | mock: 29/29 passed · dialer 8/8, core 12/12, interruption 3/3, mishearing 3/3, angry 3/3 |
| voice/post_call_survey_agent/model | done | llm: 8/29 passed · dialer 8/8, core 0/12, interruption 0/3, mishearing 0/3, angry 0/3 |
| voice/motor_claim_intake/rules | done | mock scripted: 22/22 passed · core 10/10, interruption 3/3, mishearing 3/3, angry 3/3, practice 3/3<br>mock held-out: 8/10 passed · holdout 8/10<br>mock held-out v2: 2/4 passed · holdout_v2 2/4 |
| voice/motor_claim_intake/model | done | llm scripted: 0/22 passed · core 0/10, interruption 0/3, mishearing 0/3, angry 0/3, practice 0/3<br>llm held-out: 0/10 passed · holdout 0/10<br>llm held-out v2: 0/4 passed · holdout_v2 0/4 |
| voice/it_helpdesk_voice_line/rules | done | mock scripted: 24/24 passed · core 10/10, interruption 3/3, mishearing 3/3, angry 3/3, practice 5/5<br>mock held-out: 10/10 passed · holdout 10/10<br>mock held-out v2: 4/4 passed · holdout_v2 4/4 |
| voice/it_helpdesk_voice_line/model | done | llm scripted: 0/24 passed · core 0/10, interruption 0/3, mishearing 0/3, angry 0/3, practice 0/5<br>llm held-out: 0/10 passed · holdout 0/10<br>llm held-out v2: 0/4 passed · holdout_v2 0/4 |
| voice/clinic_appointment_line/rules | done | mock scripted: 24/24 passed · core 14/14, interruption 1/1, mishearing 2/2, angry 1/1, practice 6/6<br>mock held-out: 9/10 passed · holdout 9/10<br>mock held-out v2: 4/4 passed · holdout_v2 4/4 |
| voice/clinic_appointment_line/model | done | llm scripted: 0/24 passed · core 0/14, interruption 0/1, mishearing 0/2, angry 0/1, practice 0/6<br>llm held-out: 1/10 passed · holdout 1/10<br>llm held-out v2: 0/4 passed · holdout_v2 0/4 |
| voice/courier_pickup_line/rules | done | mock scripted: 23/23 passed · core 15/15, mishearing 1/1, angry 1/1, interruption 1/1, practice 5/5<br>mock held-out: 8/10 passed · holdout 8/10<br>mock held-out v2: 4/4 passed · holdout_v2 4/4 |
| voice/courier_pickup_line/model | done | llm scripted: 0/23 passed · core 0/15, mishearing 0/1, angry 0/1, interruption 0/1, practice 0/5<br>llm held-out: 0/10 passed · holdout 0/10<br>llm held-out v2: 0/4 passed · holdout_v2 0/4 |
| voice/card_block_helpline/rules | done | mock scripted: 24/24 passed · core 12/12, mishearing 2/2, angry 1/1, interruption 1/1, practice 8/8<br>mock held-out: 9/10 passed · holdout 9/10<br>mock held-out v2: 5/6 passed · holdout_v2 5/6<br>mock held-out v3: 3/3 passed · holdout_v3 3/3 |
| voice/card_block_helpline/model | done | llm scripted: 0/24 passed · core 0/12, mishearing 0/2, angry 0/1, interruption 0/1, practice 0/8<br>llm held-out: 0/10 passed · holdout 0/10<br>llm held-out v2: 0/6 passed · holdout_v2 0/6<br>llm held-out v3: 0/3 passed · holdout_v3 0/3 |
| voice/call_quality_scorer/rules | done | item                    exact     ±1  kappa<br>empathy                  100%   100%    1.0<br>resolution                75%   100%   0.85<br>accurate_commitments      75%   100%    0.8 |
| voice/call_quality_scorer/model | done | item                    exact     ±1  kappa<br>empathy                    0%   100%    0.0<br>resolution                25%   100%    0.0<br>accurate_commitments      25%   100%    0.0 |
| generative_ui/smoke | done | answered: OK |
| generative_ui/workspace_composer_agent/rules | done | Bad drafts caught: 25 of 25 (100%)<br>Good drafts wrongly rejected: 0 of 11 (0%)<br>Known gaps that still get through: 4 of 4 |
| generative_ui/incident_war_room_agent/rules | done | scenarios.json: 12 of 12 scenarios pass (100%)<br>heldout.json: 6 of 6 scenarios pass (100%) |
| generative_ui/procurement_quote_agent/rules | done | [rules] quotes.jsonl: 12 of 12 quotes fully correct (100%); fields 100%<br>[rules] heldout.jsonl: 1 of 6 quotes fully correct (17%); fields 87% |
| generative_ui/procurement_quote_agent/model | done | [model (openrouter / deepseek/deepseek-v4.1-flash)] quotes.jsonl: 1 of 12 quotes fully correct (8%); fields 37%<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] heldout.jsonl: 0 of 6 quotes fully correct (0%); fields 27% |
| generative_ui/fraud_case_review_agent/rules | done | cases.jsonl: right 13 of 13 (100%) · to a person 5 · wrong and unreviewed 0 (0%)<br>test.jsonl: right 10 of 10 (100%) · to a person 2 · wrong and unreviewed 0 (0%)<br>unseen.jsonl: right 2 of 6 (33%) · to a person 1 · wrong and unreviewed 3 (50%) |
| generative_ui/refund_approval_agent/rules | done | [rules] cases.jsonl: right 14 of 14 (100%) · to a person 1 · wrong and unreviewed 0 (0%)<br>[rules] test.jsonl: right 7 of 8 (88%) · to a person 0 · wrong and unreviewed 1 (12%)<br>[rules] unseen.jsonl: right 0 of 6 (0%) · to a person 6 · wrong and unreviewed 0 (0%) |
| generative_ui/refund_approval_agent/model | done | [model (openrouter / deepseek/deepseek-v4.1-flash)] cases.jsonl: right 10 of 14 (71%) · to a person 1 · wrong and unreviewed 4 (29%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] test.jsonl: right 5 of 8 (62%) · to a person 0 · wrong and unreviewed 3 (38%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] unseen.jsonl: right 0 of 6 (0%) · to a person 6 · wrong and unreviewed 0 (0%) |
| generative_ui/contract_review_agent/rules | done | [rules] cases.jsonl: right 24 of 24 (100%) · to a person 1 · wrong and unreviewed 0 (0%)<br>[rules] test.jsonl: right 15 of 15 (100%) · to a person 0 · wrong and unreviewed 0 (0%)<br>[rules] unseen.jsonl: right 0 of 6 (0%) · to a person 4 · wrong and unreviewed 2 (33%) |
| generative_ui/contract_review_agent/model | done | [model (openrouter / deepseek/deepseek-v4.1-flash)] cases.jsonl: right 2 of 24 (8%) · to a person 22 · wrong and unreviewed 0 (0%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] test.jsonl: right 0 of 15 (0%) · to a person 15 · wrong and unreviewed 0 (0%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] unseen.jsonl: right 0 of 6 (0%) · to a person 6 · wrong and unreviewed 0 (0%) |
| generative_ui/deal_desk_agent/rules | done | [rules] cases.jsonl: right 8 of 8 (100%) · to a person 2 · wrong and unreviewed 0 (0%)<br>[rules] test.jsonl: right 6 of 6 (100%) · to a person 0 · wrong and unreviewed 0 (0%)<br>[rules] unseen.jsonl: right 4 of 6 (67%) · to a person 2 · wrong and unreviewed 1 (17%) |
| generative_ui/deal_desk_agent/model | done | [model (openrouter / deepseek/deepseek-v4.1-flash)] cases.jsonl: right 0 of 8 (0%) · to a person 8 · wrong and unreviewed 0 (0%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] test.jsonl: right 0 of 6 (0%) · to a person 6 · wrong and unreviewed 0 (0%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] unseen.jsonl: right 0 of 6 (0%) · to a person 6 · wrong and unreviewed 0 (0%) |
| generative_ui/claims_intake_agent/rules | done | [rules] cases.jsonl: right 4 of 4 (100%) · to a person 0 · wrong and unreviewed 0 (0%)<br>[rules] test.jsonl: right 5 of 8 (62%) · to a person 0 · wrong and unreviewed 3 (38%) |
| generative_ui/claims_intake_agent/model | done | [model (openrouter / deepseek/deepseek-v4.1-flash)] cases.jsonl: right 0 of 4 (0%) · to a person 0 · wrong and unreviewed 4 (100%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] test.jsonl: right 0 of 8 (0%) · to a person 0 · wrong and unreviewed 8 (100%) |
| generative_ui/bank_reconciliation_agent/rules | done | [rules] cases.jsonl: right 20 of 20 (100%) · to a person 9 · wrong and unreviewed 0 (0%)<br>[rules] test.jsonl: right 12 of 14 (86%) · to a person 7 · wrong and unreviewed 1 (7%)<br>[rules] fresh.jsonl: right 9 of 10 (90%) · to a person 5 · wrong and unreviewed 1 (10%)<br>[rules] fresh2.jsonl: right 7 of 8 (88%) · to a person 2 · wrong and unreviewed 1 (12%) |
| generative_ui/bank_reconciliation_agent/model | done | [model (openrouter / deepseek/deepseek-v4.1-flash)] cases.jsonl: right 15 of 20 (75%) · to a person 14 · wrong and unreviewed 0 (0%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] test.jsonl: right 9 of 14 (64%) · to a person 9 · wrong and unreviewed 1 (7%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] fresh.jsonl: right 5 of 10 (50%) · to a person 10 · wrong and unreviewed 0 (0%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] fresh2.jsonl: right 3 of 8 (38%) · to a person 8 · wrong and unreviewed 0 (0%) |
| generative_ui/vendor_due_diligence_agent/rules | done | [rules] cases.jsonl: right 41 of 41 (100%) · to a person 22 · wrong and unreviewed 0 (0%)<br>[rules] test.jsonl: right 14 of 14 (100%) · to a person 6 · wrong and unreviewed 0 (0%)<br>[rules] fresh.jsonl: right 10 of 10 (100%) · to a person 6 · wrong and unreviewed 0 (0%)<br>[rules] fresh2.jsonl: right 6 of 8 (75%) · to a person 2 · wrong and unreviewed 2 (25%) |
| generative_ui/vendor_due_diligence_agent/model | done | [model (openrouter / deepseek/deepseek-v4.1-flash)] cases.jsonl: right 29 of 41 (71%) · to a person 34 · wrong and unreviewed 0 (0%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] test.jsonl: right 8 of 14 (57%) · to a person 12 · wrong and unreviewed 0 (0%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] fresh.jsonl: right 6 of 10 (60%) · to a person 10 · wrong and unreviewed 0 (0%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] fresh2.jsonl: right 4 of 8 (50%) · to a person 8 · wrong and unreviewed 0 (0%) |
| generative_ui/roadmap_planner_agent/rules | done | [rules] cases.jsonl: right 16 of 16 (100%) · to a person 2 · wrong and unreviewed 0 (0%)<br>[rules] test.jsonl: right 6 of 12 (50%) · to a person 7 · wrong and unreviewed 1 (8%)<br>[rules] fresh.jsonl: right 9 of 10 (90%) · to a person 6 · wrong and unreviewed 0 (0%)<br>[rules] fresh2.jsonl: right 6 of 8 (75%) · to a person 4 · wrong and unreviewed 0 (0%) |
| generative_ui/roadmap_planner_agent/model | done | [model (openrouter / deepseek/deepseek-v4.1-flash)] cases.jsonl: right 2 of 16 (12%) · to a person 16 · wrong and unreviewed 0 (0%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] test.jsonl: right 2 of 12 (17%) · to a person 12 · wrong and unreviewed 0 (0%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] fresh.jsonl: right 5 of 10 (50%) · to a person 10 · wrong and unreviewed 0 (0%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] fresh2.jsonl: right 2 of 8 (25%) · to a person 8 · wrong and unreviewed 0 (0%) |
| generative_ui/experiment_readout_agent/rules | done | [rules] cases.jsonl: right 18 of 18 (100%) · to a person 1 · wrong and unreviewed 0 (0%)<br>[rules] test.jsonl: right 5 of 12 (42%) · to a person 7 · wrong and unreviewed 1 (8%)<br>[rules] fresh.jsonl: right 6 of 10 (60%) · to a person 5 · wrong and unreviewed 1 (10%)<br>[rules] fresh2.jsonl: right 6 of 8 (75%) · to a person 1 · wrong and unreviewed 1 (12%) |
| generative_ui/experiment_readout_agent/model | done | [model (openrouter / deepseek/deepseek-v4.1-flash)] cases.jsonl: right 1 of 18 (6%) · to a person 18 · wrong and unreviewed 0 (0%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] test.jsonl: right 1 of 12 (8%) · to a person 12 · wrong and unreviewed 0 (0%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] fresh.jsonl: right 2 of 10 (20%) · to a person 10 · wrong and unreviewed 0 (0%)<br>[model (openrouter / deepseek/deepseek-v4.1-flash)] fresh2.jsonl: right 1 of 8 (12%) · to a person 8 · wrong and unreviewed 0 (0%) |
| skills/smoke | done | answered: OK |
| skills/skill_eval/rules | done | 30 cases: checks passed without skills 9/120, with skills 120/120 |
| skills/skill_eval/model | done | 30 cases: checks passed without skills 9/120, with skills 9/120 |
| skills/trigger_eval/rules | done | 109 requests. Accuracy 76%; fired when none should 56%; missed the right skill 5%; picked the wrong skill 13%; invalid answers 0. |
| skills/trigger_eval/model | done | 109 requests. Accuracy 0%; fired when none should 100%; missed the right skill 0%; picked the wrong skill 100%; invalid answers 109. |
| image_video/smoke | done | answered: OK |

</details>

Full logs are in `logs/` next to this report, with the key removed. Each theme's own result files are written where that theme normally writes them.
