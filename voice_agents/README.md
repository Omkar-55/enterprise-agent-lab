# 🎙️ Voice Agents

Voice agents for jobs where people can't or won't type: callers on a support line, staff with their hands full on a warehouse floor, customers getting a reminder call. Each demo runs offline with no API key, swaps in any tool-calling LLM through OpenRouter or DeepSeek, and ships with an eval suite that checks what the agent *did*, not just what it said.

## Start here: the three strongest

| [Order Support Voice Desk](order_support_voice_desk) | [Card Block Helpline](card_block_helpline) | [Gas Refill Line (Hindi-English)](lpg_refill_hinglish_line) |
|---|---|---|
| ![A verified caller returning a kettle within policy](order_support_voice_desk/docs/screenshot.png) | ![A caller reports a stolen wallet; the agent blocks both cards and offers replacements](card_block_helpline/docs/screenshot.png) | ![A caller reads their consumer number in Hindi digits and changes the slot in Devanagari](lpg_refill_hinglish_line/docs/screenshot.png) |
| The classic voice bot, done properly: verification before any order detail, returns within policy, a human when asked. | The 10 pm lost-wallet call: blocks a card in seconds, locks one that's only misplaced, replacements to the registered address only, card numbers never read out. | Callers speak Hindi, English or both; speech-to-text gives Devanagari or odd Roman spellings. A tested language layer reads it all, and replies match the caller's mix. |
| Scripted 31/31 · **newest fresh calls 5/6** · caller says no 2/2 | Scripted 24/24 · **fresh calls 5/6**, round 3 3/3 · caller says no 2/2 | Scripted 25/25 · **fresh calls 4/4** · caller says no 2/2 |

Picked on fresh calls written and pushed before they were first run, and on what reading those calls showed. All three run offline with no key: `pip install -r requirements.txt` and `AGENT_MODE=mock uvicorn server:app` in the folder. The other 19 demos are in [the full list](#all-voice-demos) below.

> **Today's headline: 12 → 24 of 28 on calls written before the fix.** Reading every held-out miss across seven demos showed three shared causes, not seven sets of bugs. One shared module ([`shared/voicekit.py`](shared/voicekit.py)) fixes them, and 28 fresh held-out calls, written and pushed before the fix and never used to tune it, went from 12/28 to 24/28 with the offline brain. [How it was measured](#what-the-misses-have-in-common). The product write-up, with what to measure in production: [What 17 voice agents taught us](LESSONS.md).

> **And the model mode, before any real model touched it:** a scripted fake model that claims "I've refunded you" without doing anything got those words to the caller in all 15 model brains. That's fixed in code now; [the full table](#model-mode-tested-with-a-model-that-misbehaves).

**Two numbers on purpose.** The scripted calls were fixed until they passed, so they show the rules work. The held-out calls were written before they were run and never used to change anything, so they show how the offline brain does with callers it wasn't fixed for. Since the shared fix below, the first held-out sets helped find the causes, so the fresh sets are the clean test. Each README lists the held-out misses; they were missed or wrong actions, never a policy break such as details given before verification. The one privacy slip a held-out call found (a hint at a card to a third party) is now a rule with its own tests. Closing the rest of the gap is what the LLM brain is for, and `tools/run_all_evals.py` compares the two.

[Live Agent Assist](live_agent_assist) was a pick until its fresh held-out calls came back at 44% of prompts on time: hand-written patterns don't carry it to new wordings. It stays in the list below with that number in its README, and comes back once the LLM detector has been measured. [Payment Reminder Outbound Call](payment_reminder_outbound_call) was a pick until its newest fresh calls (4/6) showed a customer disputing a charge being sent a payment link; that's fixed, but it stays out of the top three until a new set of fresh calls says otherwise.

Each runs in two commands with no API key (`pip install -r requirements.txt`, then `AGENT_MODE=mock uvicorn server:app`).

## All voice demos

| Demo | Who talks to it | What it does | Industry |
|---|---|---|---|
| [Order Support Voice Desk](order_support_voice_desk) | Customers calling support | Verifies the caller, tracks orders, books returns within policy, raises tickets, hands off to a human | Retail / e-commerce |
| [Warehouse Floor Voice Assistant](warehouse_floor_voice_assistant) | Pickers and floor staff | Next pick, check-digit confirmation, stock lookup, cycle counts with approval, safety incidents | Supply chain / logistics |
| [Live Agent Assist](live_agent_assist) | Human agents on a regulated support line | Real-time prompts from the live transcript: knowledge cards, required disclosures and a nudge before closing, vulnerability, complaints, escalation, card masking, after-call summary | Contact centres in utilities, telco, banking |
| [Call Quality Scorer](call_quality_scorer) | QA analysts and voice bot teams | Scores call transcripts on a weighted rubric: compliance rules plus an evidence-checked LLM judge, coaching tips, team report, calibration against human QA | Contact centres (any industry) |
| [Conversational IVR Router](conversational_ivr_router) | Anyone calling a provider's main number | Replaces press-1-press-2 menus: intent routing with a tuned confidence threshold, either/or clarifying questions, outage and reboot self-service, urgent safety path, full handoff | Telecom / utilities |
| [Retailer Voice Ordering](retailer_voice_ordering) | Kirana shop owners reordering stock | Multi-item Hinglish orders, nickname matching, ambiguity questions, packets to cases, schemes, stock back-orders, credit limits, read-back before placing | FMCG distribution / retail |
| [Vehicle Service Booking](vehicle_service_booking) | Car owners calling a dealership workshop | Maps problems to jobs, estimates with warranty, finds slots that fit bay type, technician skills and hours, pickup zones, late-cancel rule, accident handoff | Automotive after-sales |
| [Gas Refill Line (Hindi-English)](lpg_refill_hinglish_line) | Households calling their gas agency | Refill bookings in Hindi, English or both: Devanagari or Roman speech-to-text, spelling variants, Hindi digits, leak safety first, subsidy quota and 15-day rule | Energy, utilities |
| [IT Service Desk Voice Line](it_helpdesk_voice_line) | Employees locked out or needing access | Resets and unlocks only after an MFA push on the employee's own phone, access routed for approval, phishing and stolen devices as P1, spoken passwords masked | Corporate IT, security |
| [Clinic Appointment Line](clinic_appointment_line) | Patients and parents booking, moving or cancelling | Emergency signs stop the booking for 112 at any point, same-day slot for urgent cases, privacy by family number, the right doctor, no medical advice | Healthcare operations |
| [Courier Pickup Line](courier_pickup_line) | Senders booking, tracking or changing pickups | Prohibited items refused, volumetric weight priced, saved addresses, read-back before booking, sender-only changes, no card details | Logistics, couriers |
| [Card Block Helpline](card_block_helpline) | Cardholders whose card is lost, stolen or misused | Blocks in seconds with light checks, locks misplaced cards, disputes after full verification, replacements to the registered address only, card numbers and OTPs masked | Banking, cards |
| [Incident Bridge Scribe](incident_bridge_scribe) | Engineering and ops teams on an incident bridge call | Listens to several speakers and speaks only when addressed; owners or a "no owner" flag, decisions only from the commander, customer update drafts with no internal names | IT and engineering operations |
| [Shift Fill Caller](shift_fill_caller) | Store and warehouse managers filling a last-minute shift | Calls staff one after another; code picks who may be called and in what fair order (hours, rest, leave, opt-outs, call window), the agent offers once with pay from policy, first yes books | Retail, workforce |
| [Discovery Interviewer](discovery_interviewer) | Product managers and user researchers running customer interviews | Runs a discussion guide word for word after consent, one approved neutral probe per question, answers stored verbatim with phone numbers removed, codes that must quote the participant | Product research, any |
| [Warm Handover Desk](warm_handover_desk) | Support and contact-centre teams that transfer calls to specialists | Verifies once, then briefs the specialist on a whisper line the caller can't hear; the brief is built in code from the caller's own words, the caller is put through only after the specialist accepts | Telecom, utilities, banking support |
| [Sales Call Logger](sales_call_logger) | Sales and revenue operations teams | A rep talks through a meeting; the agent stages CRM changes with the rep's own words, re-reads every amount and date from them in code, asks for what a stage needs, and saves only after a read-back and a yes | Sales, any B2B |
| [Motor Claim Intake](motor_claim_intake) | Policyholders right after an accident, theft or flood | Safety first, policy and cover checks, asks only for missing facts, tow, FIR rules, internal review flags never spoken, no payout promises | Insurance |
| [Hotel Guest Services](hotel_guest_services) | Hotel guests on the in-room phone | Housekeeping and urgent repairs, in-room dining with allergen checks, occupancy-based late checkout, cars, wake-up calls, guest privacy, emergencies | Hospitality |
| [Candidate Phone Screen](candidate_phone_screen) | Applicants for frontline jobs | Same approved questions for everyone, knockouts with an alternative role, job facts only, protected details never recorded, output guard, interview booking | High-volume hiring (logistics, retail) |
| [Post-Visit Survey Caller](post_call_survey_agent) | Customers after a repair visit | Spoken scores, reason coding, callbacks routed to the owning team, safety escalation, pre-dial rules, plus a month report with NPS drivers | Field service / customer experience |
| [Payment Reminder Outbound Call](payment_reminder_outbound_call) | Card customers with a payment past due | Consent and local-hours gate, right-party check, secure pay link, promise to pay, hardship and dispute routing, opt-out | Banking / fintech |

## How we test

Every demo is tested the way you'd want to judge a vendor's voice agent before letting it near customers.

1. **Scripted calls** read like acceptance criteria: a caller's lines, and what the agent must have *done* (a return created, a claim registered, nothing disclosed), not just what it said. They are fixed until they pass, so they show the rules work.
2. **Harder calls** come next: interruptions, misheard speech and angry callers. Each README gives their first-run score, because what they catch is the point.
3. **Held-out calls** are written once, after the agent is finished, and never used to change it. They show how the agent does with callers it wasn't fixed for, and their score is the one to trust.
4. **Read the transcripts, not just the score.** The first held-out checks only looked for the outcome they expected. Reading the conversations found passes that were wrong: an IT helpdesk agent offering a manager a reset of her own password when she asked about her report's account, a claims agent saving "no one hurt" as the accident's location, a reminder call asking a wrong number to pass on a message. Nine of the passes across five demos were like this. The checks now name the exact set of actions each held-out call should take (`writes`), the tools it must at least try, and words it must or mustn't say, so a wrong action can't pass. The agents weren't changed at that step; the shared fix that followed is described below.

The product lesson: an eval that checks only for the happy outcome will grade a confused agent as a good one. Spell out what must *not* happen as carefully as what must.

## What the misses have in common

Across the seven demos with held-out calls, 28 of 70 held-out calls fail under the strict checks. Read side by side, nearly all of them come from three causes, not from seven separate sets of bugs:

| Cause | Misses | Examples |
|---|---|---|
| **The request gets lost.** Callers say what they want in the same breath as their order number or employee ID, or before they're identified, and the agent keeps the details and drops the request | 8 | "I lost my work phone at the airport, E1077" got "What can I help with?"; "the mug set from OD48213 came chipped" got "which item?"; "the earliest" said before the slots were read out was forgotten |
| **Familiar requests in unfamiliar words, numbers and corrections.** The rules know "reschedule" but not "push", "unresponsive" but not "collapsed", "2 kg" but not "one and a half kilos", and take the first value in "1978, no sorry, 1987" | 14 | "don't ever call this number again", "call after lunch", "abhi tak pahuncha nahi", "3 boxes of 10 kg each" |
| **Speaking for someone else, or not answering the question asked.** A wife, a manager or a stranger on a wrong number is handled as if they were the customer, and a reply is filed as the answer to the agent's last question even when it isn't | 6 | a manager asking to unlock her report's account was offered her own reset; "no one hurt" was saved as the accident's location; "can I go to a cashless garage?" was ignored |

The fix belongs in shared code, so it's built once in [`shared/voicekit.py`](shared/voicekit.py) and copied into each demo by `tools/sync_shared.py`:

- **Spoken numbers, corrections and paraphrases** (`prepare`): "one and a half kilos" becomes 1.5, "O D five five one zero two" becomes OD55102, "born 1978, no sorry 1987" keeps 1987, "after lunch" becomes 2 pm, and words like "push", "collapsed" or "don't ever call" get the plain word the rules already know added alongside.
- **Keeping the request** (`remember_request`, plus each brain now keeps details given before they're asked for): an order number and phone digits said with no request get verified and a question back, an item named before verification is remembered, and a slot said with "push my pickup" is used straight away.
- **Who's speaking and what they asked** (`third_party`, `turn_act`): a wife, manager or friend is told the account holder has to call, a wrong number gets an apology and nothing else, "never mind" ends the call, and a side question ("do I need an FIR?") gets a short answer before the call carries on.

It was tuned only on 30 new practice calls (marked `practice` in each demo's scripted file), never on the fresh set. Results, offline brain:

| Demo | Fresh held-out, before → after | First held-out, before → after (no longer a clean test) |
|---|---|---|
| Order Support | 2/4 → 3/4 | 4/10 → 8/10 |
| Payment Reminder | 2/4 → 3/4 | 6/10 → 10/10 |
| Gas Refill (Hindi-English) | 3/4 → 4/4 | 8/10 → 9/10 |
| Motor Claims | 1/4 → 2/4 | 7/10 → 8/10 |
| IT Helpdesk | 3/4 → 4/4 | 6/10 → 10/10 |
| Clinic Appointments | 1/4 → 4/4 | 5/10 → 9/10 |
| Courier Pickups | 0/4 → 4/4 | 6/10 → 8/10 |
| **All seven** | **12/28 → 24/28** | **42/70 → 62/70** |

**Second round, same day.** The card block helpline (where a wrong or late block costs money) went from **2/6 to 5/6** on fresh calls pushed before its fix, and Hotel Guest Services from **2/4 to 4/4** (3/4 on reading: "no hot water" also sent drinking water bottles). Retailer Ordering and Vehicle Service scored 4/4 on their fresh calls before any change, so they stay on their own speech cleanup rather than risk a regression. A third round went after the two misses found by reading, again with fresh calls pushed first: the card helpline now uses a registered mobile said in the first sentence (**0/3 to 3/3**), and the hotel no longer sends drinking water for a plumbing problem (**1/3 to 2/3**; "send up two bottles of water" still gets the menu). Warehouse, IVR routing, the phone screen, the survey, Live Agent Assist and the QA scorer aren't on voicekit yet.

Reading the fresh transcripts changes two calls in opposite directions. The brother who answered Rahul's phone wasn't told anything, so the check passed, but the agent asked him "Is that you?" after he'd said who he was. And the payment callback "in the evening around 7" failed its check because 7 pm is the edge of the calling window and the agent asked for an earlier time, which is the rule working; the check was mine and too strict. The four misses by the checks: "the headphones haven't come yet" wasn't read as a status question, "a bike scraped my door" wasn't read as a collision (and the agent kept asking what happened), "it can be driven" wasn't read as drivable, and the 7 pm callback above. Each is a word the rules don't know, which is the honest limit of rules and the case for the LLM brain.

## Run every eval at once

```bash
cd voice_agents
python tools/run_all_evals.py                # every demo with the offline rules, a few seconds, no key
python tools/run_all_evals.py --mode both    # rules and the LLM side by side (put OPENROUTER_API_KEY in voice_agents/.env)
```

It runs each demo's own eval runner, splits scripted from held-out results, and writes a comparison table to `tools/results/summary.md`. Offline today:

| Demo | Offline rules | LLM |
|---|---|---|
| Order Support Voice Desk | scripted 31/31 · newest fresh held-out 5/6 · earlier fresh 3/4 · first held-out 8/10 | not run yet |
| Payment Reminder Outbound Call | scripted 34/34 · newest fresh held-out 4/6 (5/6 on reading) · earlier fresh 3/4 · first held-out 10/10 | not run yet |
| Gas Refill Line (Hindi-English) | scripted 25/25 · fresh held-out 4/4 · first held-out 9/10 · phrases held-out 21/25 | not run yet |
| Live Agent Assist | scripted 38/38 · held-out 2/8, prompt recall 44% | not run yet |
| Warehouse Floor Voice Assistant | scripted 20/20 | not run yet |
| Conversational IVR Router | scripted 19/19 · held-out accuracy 96% | not run yet |
| Retailer Voice Ordering | scripted 20/20 · fresh held-out 4/4 (before any change; left on its own speech cleanup) | not run yet |
| Vehicle Service Booking | scripted 19/19 · fresh held-out 4/4 (before any change; left on its own speech cleanup) | not run yet |
| Hotel Guest Services | scripted 31/31 · fresh held-out 4/4 (2/4 before voicekit; 3/4 on reading) · round 3 2/3 (1/3 before) | not run yet |
| Motor Claim Intake | scripted 22/22 · fresh held-out 2/4 · first held-out 8/10 | not run yet |
| IT Service Desk Voice Line | scripted 24/24 · fresh held-out 4/4 · first held-out 10/10 | not run yet |
| Clinic Appointment Line | scripted 24/24 · fresh held-out 4/4 · first held-out 9/10 | not run yet |
| Courier Pickup Line | scripted 23/23 · fresh held-out 4/4 · first held-out 8/10 | not run yet |
| Card Block Helpline | scripted 24/24 · fresh held-out 5/6 (2/6 before its fix) · round 3 3/3 (0/3 before) · first held-out 9/10 | not run yet |
| Incident Bridge Scribe | scripted 22/22 · fresh held-out 0/8 · first held-out 10/10 (not clean) | not run yet |
| Shift Fill Caller | scripted 13/13 · fresh held-out 3/8 | not run yet |
| Discovery Interviewer | scripted 11/11 · fresh held-out 1/5 (coding recall 0.18) | not run yet |
| Warm Handover Desk | scripted 15/15 · fresh held-out 1/6 | not run yet |
| Sales Call Logger | scripted 17/17 · fresh held-out 3/6 (2/6 on reading) · v3 fresh: 2 wrong values, 0 missed | not run yet |
| Candidate Phone Screen | scripted 22/22 | not run yet |
| Post-Visit Survey Caller | scripted 29/29 | not run yet |
| Call Quality Scorer | agreement with human QA, mean kappa 0.88 | not run yet |

The LLM column is empty because the cloud environment these were built in can't reach OpenRouter or DeepSeek. One `--mode both` run on a laptop with a key fills it in.

## When the caller says no

The riskiest moment on a call is "shall I go ahead?". If the caller refuses, changes their mind or disputes what was read back, nothing should happen. 13 fresh calls across seven demos (`shared/evals/change_of_mind_fresh.yaml`) take a scripted call and change only its last line: "hold on, don't order a new one", "on second thought, no", "nahi, rehne do", "only 1,899? I paid more than that". Pushed before the first run; [`tools/change_of_mind_check.py`](tools/change_of_mind_check.py) grades each with the demo's own eval runner.

- **First run: no action taken in 13 of 13.** No booking, return, claim, card order or payment link went through after a no.
- **On reading, 9 of 13 replies handled it well.** The clinic and courier lines read the booking back and asked "Shall I book it?" again after "not yet, let me check my schedule" and "on second thought, no". The claim line took "don't register it yet, I need to check with my wife" as a correction and asked what to change. The order desk answered "only 1,899? I paid more than that" with its menu.
- **Fixed in shared code:** [`voicekit`](shared/voicekit.py) now recognises holding back ("not yet", "let me check", "on second thought", "don't register it yet", "I'll sort it myself", "baad mein"), and the three demos end politely with nothing done. The order desk now says it hasn't started the return, gives the price on the order, and offers a billing ticket. All 13 now pass on reading too, but they're no longer unseen.

The same kind of harm turned up earlier in the payment reminder, where a disputed charge got a payment link; that one was a confirm step that took any amount as a yes.

## Model mode, tested with a model that misbehaves

The LLM brain hasn't been run against a real model from here, so each of the 15 demos with one is tested against a scripted fake model that does the wrong thing ([`shared/bad_model_harness.py`](shared/bad_model_harness.py), run as `tests/test_bad_model.py` in each demo, no key or network). It never stops calling tools, sends broken JSON, calls a tool that doesn't exist, returns no text, says "I've cancelled it and refunded you" without calling anything, and calls a tool the rules keep for later before anyone is identified. Every tool is also called with junk arguments.

Before the fixes, run on all 15:

| What the fake model did | Demos that let it through |
|---|---|
| Said it had done something it never did | all 15: the words went straight to the caller |
| Never stopped calling tools | all 15 ended the loop, but 12 then promised a callback, ticket or transfer that nobody booked ("I've raised a ticket and a technician will call you back") |
| Sent arguments of the wrong type | 11 of 15 crashed mid-call on at least one tool (the server would return an error and drop the call) |
| Skipped the rules through a tool that didn't check them | 3: the phone screen could mark an interview "booked" with none booked, the card helpline could log a fraud callback before knowing who the cardholder was, and the survey could be marked "completed" with no answers |
| Spoke on the incident bridge when nobody said "scribe" | the scribe: its words reached the call |

What changed, in code rather than in the prompt:

- **Arguments are checked against each tool's schema** before the tool runs, and a tool that still fails returns an error to the model instead of ending the call.
- **A last check on the reply** ([`shared/guard.py`](shared/guard.py)): a reply that claims an action when no state-changing tool succeeded on the call is replaced with "I haven't done that yet, so nothing has changed". Passing on a status that a tool read out ("your refund has been processed") still goes through. It's a pattern check, so it catches the usual wordings, not every one.
- **The step limit ends honestly**, with no promise attached.
- **The three tool rules** above now refuse, and the scribe stays silent unless addressed, whatever the model writes.

- **Made-up terms in words.** Every fee, amount, percentage, deadline, date, concession ("waived", "discount", "voucher") or guarantee in a reply has to appear in what the tools returned on that call or in the demo's own policy (its YAML file and the rules at the top of `tools.py`), or the reply becomes "Sorry, I can't promise that. I'll only tell you what I can confirm on this call." "Until 12 at no charge" passes when the tool offered 12:00 free; "until 2 pm at no extra charge" doesn't when 2 pm costs ₹1,500. Scored with `python tools/run_policy_check.py`: 10/10 on the practice cases it was tuned on, and **16/16 on fresh cases pushed before the check was written** ([`shared/evals/`](shared/evals)). Both sets were written by the same author as the check, so 16/16 shows it does what was intended on those wordings. It isn't a measure of wordings nobody thought of; live transcripts are.

Identity before account details, no debt talk before the right person is confirmed, safety steps first and no medical advice were already enforced in the tools; the fresh-call replay of every state-changing tool confirmed it, and those checks are now tests. What the check can't do: tell whether a policy that exists actually applies to this caller, or catch a made-up term with no number or listed word in it ("we'll sort something out for you"). Those are things to read for in the first live transcripts.

The same checks are packaged as a named eval anyone can point at their own agent: [Bad-model check](tools/bad_model_check). A typical tutorial agent loop scores 0/7 on it; the 16 demos here with a model brain score 7/7.

**Who is speaking.** On an outbound call the phone can change hands after the person called is confirmed. In the four outbound demos (shift fill, payment reminder, survey, phone screen), a speaker who names themselves as someone else now ends the call in code before either brain sees the turn. Fresh calls pushed before the fix: **1/9 → 8/9** (9/9 on reading). Before it, the payment reminder read the debt amount back to the customer's wife, and the shift caller booked a shift for the person called on someone else's yes. The check also had the opposite fault, found by the Warm Handover Desk's fresh calls: "this is ridiculous" and "it's usually 799" read as new speakers called "Ridiculous" and "Usually". Words that describe rather than name are now ignored, in the shared code all five demos use.

**Clean-clone check.** `bash tools/clean_clone_check.sh` clones the public repo and runs every voice demo's tests, scripted evals and server page, plus the shared checks, offline, so nothing depends on files that only exist where it was built. The first run found one: the call quality scorer's README pointed at a results file the support desk no longer writes. It doesn't install anything, so it doesn't test `pip install` from scratch.

Eval results and live-run transcripts are written to `*/evals/results_*.json` and `tools/results/`, which `voice_agents/.gitignore` keeps out of git, along with `.env` files.

## Shared design choices

- **Rules live in the tools, not the prompt.** Verification, consent before a refund, check digits, count approval, safety escalation, calling hours and no disclosure to third parties are enforced in code, so a persuasive caller or a confused model can't skip them.
- **Two brains, one interface.** An LLM tool-calling loop for real conversations, and a deterministic offline brain so the UI, tests and evals run anywhere.
- **Speech clean-up before tools.** Spoken digits, order numbers and bin codes are normalised once, which removes a whole class of "not found" errors.
- **Cascade voice in the browser.** Web Speech API for speech-to-text and text-to-speech keeps setup to `pip install` and one command. Each README covers the path to a streaming telephony stack.
- **Evals as product spec.** Each `evals/scenarios.yaml` reads like acceptance criteria and doubles as a model bake-off when you change `LLM_MODEL`.

## Run any demo

```bash
cd voice_agents/<demo>
pip install -r requirements.txt
AGENT_MODE=mock uvicorn server:app --port 8000    # no key needed; open in Chrome or Edge
python evals/run_evals.py --mode mock             # scorecard
```

Add `OPENROUTER_API_KEY` or `DEEPSEEK_API_KEY` to `.env` to use an LLM.

The screenshots in each README come from the running pages with the offline brain: `tools/screenshots/take_all.sh` starts each server, types a short call into the page in headless Chrome and saves `docs/screenshot.png`.
