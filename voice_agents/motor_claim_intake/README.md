# 🚗 Motor Claim Intake

The first call after a car accident, theft or flood: a voice agent that makes sure everyone is safe, checks the policy, asks only for the facts it hasn't heard yet, sends a tow truck when the car can't move, and registers the claim with the insurer's rules applied. It never promises a payout and never tells the caller about the internal review checks.

![A caller reports a lorry hitting their car on NH 48; the agent verifies the policy, arranges a tow and declines to say whether the claim is approved](docs/screenshot.png)

Everything is fictional (Suraksha General Insurance, its policies and garages). Runs with **no API key** (offline brain), or with any tool-calling LLM through **OpenRouter** or **DeepSeek**.

## Who it's for

| | |
|---|---|
| **Users** | Policyholders calling right after an accident, theft, flood or fire, often stressed and sometimes still at the roadside |
| **Buyer** | Claims head at a motor insurer or a broker's claims desk |
| **Job to be done** | Take first notice of loss around the clock, get a complete claim file on the first call, and get the surveyor and tow moving |
| **Why it's hard** | People tell the story in their own order, safety comes before paperwork, cover rules differ by policy, and the caller must never hear "approved" or "under review" |

## What's enforced in code

| Rule | Where |
|---|---|
| Anyone hurt or still on the road: call 112 and get away from traffic, said before any question | `safety_check`, first reply |
| The caller is verified by policy number or car registration plus the last four digits of the registered mobile; two wrong tries go to a claims officer | `verify_policy` |
| A lapsed policy can't take a claim; the caller hears the end date and gets a callback | `check_cover` |
| Third-party-only cover can't take an own-damage claim; it can take a third-party claim when another vehicle or person was involved | `register_claim` |
| A claim needs the type, date, place, injuries and whether the car can be driven; theft and injury claims also need the police FIR number. Future dates are refused | `record_details`, `register_claim` |
| A tow only when the car can't be driven, to the network garage in the policy's city | `arrange_tow` |
| Review signals are recorded for the claims team and never spoken: reported more than 7 days late, within 3 days of the policy starting, a third claim this year | `register_claim` |
| No promise of approval or amount, however the caller asks | brain and `reply_never` checks |

The agent reads facts in whatever order they come ("someone rear-ended me at the Silk Board signal last night around 9, nobody's hurt") and asks only for what's still missing, one question at a time.

## Quick start

```bash
cd voice_agents/motor_claim_intake
pip install -r requirements.txt

AGENT_MODE=mock uvicorn server:app --port 8011   # http://localhost:8011 in Chrome or Edge
python cli.py --mock                             # terminal version
python evals/run_evals.py                        # 19 scripted calls + 10 held-out calls
pytest -q                                        # 11 tests
```

| Policy | Mobile ends | Try |
|---|---|---|
| MP-50112, Ananya, comprehensive | 1122 | "someone rear-ended me at the Silk Board signal last night, nobody is hurt", "my car was stolen from outside my house last night" |
| MP-50147, Vikram, third party only | 2233 | own damage (refused) or "I bumped into a bike, the rider is fine" (third-party claim) |
| MP-50190, Neha, lapsed on 10 Dec | 3344 | any claim: callback, no registration |
| MP-50203, Rohit, started 27 Dec | 4455 | a claim from yesterday: registered, flagged for the claims team only |
| MP-50231, Farah, two claims this year | 5566 | a third claim: registered, flagged for the claims team only |

For an LLM: `cp .env.example .env` and set `OPENROUTER_API_KEY` or `DEEPSEEK_API_KEY`. **The LLM brain has not been run on a live model yet**; its tool loop is tested against a fake client.

## Evals

| Set | Calls | Offline |
|---|---|---|
| Core: drivable and towed collisions, theft with and without an FIR, injuries with safety first, lapsed policy, third-party-only cover both ways, a claim days after the policy started, a failed verification | 10 | 10/10 |
| Interruptions: a date corrected mid-call, "will you pay the full amount?", a place changed at the read-back | 3 | 3/3 |
| Mishearing: the registration spelled out with "double two", the policy number read digit by digit, "ten days ago" and a late report | 3 | 3/3 |
| Angry callers: "just register it", "I want a real person", "is it approved or not?" with the car wrecked | 3 | 3/3 |
| **Held-out calls** (written with the scripted calls, before the first run, never used to change the agent) | 10 | **7/10** (strict checks; 9/10 under the first, looser ones) |

The scripted calls passed 12 of 19 on their first run. Theft calls were asked about injuries, "on NH 48" and named places like "Majestic" weren't read as locations, "hit a wall" counted as another party (which let an own-damage claim through on third-party cover), "the rider is fine" wasn't read as no injuries, and a long answer starting with "yes" was taken as "yes, someone was hurt". All are fixed. A payout question at the read-back used to be treated as a correction; it now gets the answer and the read-back question again.

The held-out miss: "submerged in the basement" was recorded as "The Basement" instead of the caller's home, because only "my basement" counts as home. Reading the transcripts, one pass was weak: in the Hindi-English windshield call the place wasn't caught from "Electronic City flyover pe", so when the agent asked where, the next answer ("no one hurt") was saved as the location. A cashless-garage question was also ignored, though that call's claim was right. The held-out checks now list the exact actions each call should take and what it must say, so both count as misses: **7/10**. The agent wasn't changed. No held-out call promised a payout or mentioned a review.

**Shared fix, 29 December.** The common causes of the held-out misses across seven demos are fixed once in `shared/voicekit.py` (see the voice README). Fresh held-out calls (`evals/holdout_v2.yaml`) were written and pushed before the fix: **1/4 before, 2/4 after**. The first held-out set went from 7/10 to 8/10, but it helped find the causes, so it's no longer a clean test. The fresh misses: "a bike scraped my door" wasn't read as a collision and the agent kept asking what happened, and "it can be driven" wasn't read as drivable.

## PM notes

| Metric | Why |
|---|---|
| Claim files complete on the first call (no follow-up call for missing facts) | The main win over a call-back model |
| Seconds to safety advice when someone is hurt | Must be the first reply, every time |
| Tows dispatched per not-drivable claim, and time to arrival | What the stranded caller cares about most |
| Review flags raised and the share confirmed by investigators | Shows whether the signals are worth an investigator's time |
| Calls where a payout was asked about | A training and expectation-setting signal for the surveyor visit |

**Tradeoffs**: the review checks are signals for a person, not decisions, so nobody is refused by the bot on a hunch; the agent registers a claim before the surveyor sees anything, which keeps the call short but means the claim file can change later; FIR rules follow common Indian practice for theft and injury and would be configured per insurer.

**Next**: photo upload by SMS link during the call; garage choice and cashless eligibility; Hindi and regional languages; a live handoff to a claims officer with the file on screen.

## Files

```
policies.yaml     fictional policies, garages, reporting window
app/extract.py    facts from free speech: type, date, time, place, injuries, drivable, other vehicle, FIR, registrations
app/tools.py      safety, verification, cover, required facts, tow, registration with internal review flags, callbacks
app/brains.py     LLM tool loop and offline brain (asks only for what's missing)
server.py, static/, cli.py, evals/, tests/
```
