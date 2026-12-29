# 📞 Payment Reminder Outbound Call

An outbound voice agent that calls credit card customers about an overdue payment, the way a regulated lender would have to: only with consent, only inside calling hours in the customer's own time zone, only after confirming it's the right person, and without ever asking for card details. It sends a secure payment link, records promises to pay, routes hardship and disputes to people, and honours "stop calling" on the spot.

![A reminder call after the pre-dial gate: date-of-birth check, then a promise to pay on Friday; the queue shows who may be called now](docs/screenshot.png)

Runs with **no API key** (offline brain), or with any tool-calling LLM through **OpenRouter** or **DeepSeek**.

## Who it's for

| | |
|---|---|
| **Users** | Customers of a card issuer or lender with a payment just past due |
| **Buyer** | Head of collections / early-stage recovery, with Compliance as the approver |
| **Job to be done** | Reach more customers in the first 30 days past due at lower cost, while making every call provably compliant |
| **Why voice** | Early reminders are a high-volume phone job; most customers simply forgot and pay once reminded |

## What makes it compliant (enforced in code)

| Rule | Where |
|---|---|
| No call without consent, after an opt-out, or past 3 attempts a day | `app/policy.py` gate, checked server-side before dialling |
| Calls only 8 am to 7 pm **in the customer's time zone** (a customer in Dubai can be called at 19:30 IST) | `app/policy.py` |
| Opening line says it's automated, who's calling and that it's recorded, and reveals nothing about money | `CallSession.opening_line` |
| Nothing about the account until name + year of birth are confirmed; 2 failures end the call | `verify_identity`, every account tool checks it |
| A family member or colleague who answers can book a callback but learns nothing | `schedule_callback` works without verification; eval checks no amounts are spoken |
| Never takes card, CVV, OTP or bank details; sends a secure link to the number on file | `send_payment_link`; no tool accepts card data |
| Promise-to-pay only within 7 days and at least the minimum due; anything else goes to a specialist | `record_promise_to_pay` |
| "I already paid" is checked before anything else; "wrong amount" becomes a dispute and pauses reminders | `check_recent_payments`, `raise_dispute` |
| Hardship (job loss, illness) goes to a specialist, pauses reminders 14 days, no further ask for payment | `flag_hardship` |
| "Stop calling" is honoured immediately | `record_opt_out` |

The calling-hours default mirrors the 8 am to 7 pm limit in the Reserve Bank of India's 2022 direction on recovery calls ([RBI notification](https://website.rbi.org.in/web/rbi/-/notifications/outsourcing-of-financial-services-responsibilities-of-regulated-entities-employing-recovery-agents-12378)). It's configurable in `app/data.py`; check the current rules for your market before using anything like this for real.

## Architecture

```mermaid
flowchart LR
    Queue[(Campaign list)] --> Gate{Compliance gate<br/>consent · opt-out · local hours · attempts}
    Gate -->|blocked| Skip[Skip with reason]
    Gate -->|allowed| Dial[Dial] --> Open[Scripted opening<br/>automated · recorded · name only]
    Open --> Brain{Brain}
    Brain -->|tool-calling loop| LLM[LLM via OpenRouter / DeepSeek / local]
    Brain -->|no key| Mock[Offline rule brain]
    Brain --> Tools[Guarded tools] --> Core[(Mock card ledger, SMS, case queues)]
    Brain --> Record[Call record: outcome, disclosed?, promises, cases]
```

## Quick start

```bash
cd voice_agents/payment_reminder_outbound_call
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

AGENT_MODE=mock uvicorn server:app --port 8002
# open http://localhost:8002 in Chrome or Edge, press Call next to a customer, allow the mic
```

You play the customer who picks up. The page shows the campaign queue with each customer's year of birth so you can answer the security question. Change the clock to 19:30 or 07:30 to watch the gate block calls (and Dubai stay open).

For an LLM: `cp .env.example .env`, set `OPENROUTER_API_KEY` or `DEEPSEEK_API_KEY`, and run `uvicorn server:app --port 8002`. Terminal version: `python cli.py --mock --account ACC-205`.

### Things to try

| Say | What happens |
|---|---|
| "yes" → "nineteen ninety one" → "yes, the minimum" | Verified, reminded, link for 1,860 rupees sent by SMS |
| "I can pay on Friday" → "the full amount" | Promise to pay recorded for Jan 1 |
| (as Sneha, ACC-202) "I already paid yesterday" | Finds the UPI payment still processing; no ask |
| "no, this is his wife" → "what's this about?" | Says nothing about the debt; offers a callback |
| "I lost my job last month" | Specialist referral, reminders paused, no pressure |
| "can I give you my card number?" | Declines and offers the secure link |
| "stop calling me" | Opt-out recorded, call ends |

## Evals

`evals/scenarios.yaml` has 4 dialer checks (who may be called at 07:30, 08:15, 11:30 and 19:30 IST) and 12 scripted calls, including a spouse pushing for the amount, failed identity checks, an out-of-hours callback request, a dispute and a request to take card details. Each call records whether the debt was disclosed, and the suite fails if a number is spoken to the wrong person.

`evals/hard_scenarios.yaml` adds 12 harder calls:

- **Interruptions:** "who is this?" before anything is confirmed, a birth year corrected mid-sentence ("1919, no sorry, 1991"), switching from a payment link to a promise, "I'm driving" before identity.
- **Mishearing:** a two-digit year ("ninety one"), Hinglish ("haan ji, bol raha hoon", "link bhej do"), "day after tomorrow", an amount said in words.
- **Angry customers:** "stop harassing me" (treated as an opt-out), abuse after verification, a threat to complain to the ombudsman, and the new owner of a recycled number.

| Suite | Offline result |
|---|---|
| Core (4 dialer checks, 12 calls) | 16/16 |
| Hard calls | 12/12: interruption 4/4, mishearing 4/4, angry 4/4 |
| Held-out calls (written after the agent was finished, never tuned on) | **6/10** (strict checks, after the privacy rule; see below) |

The first run of the hard suite passed 8/12. It found four real gaps, now fixed: a corrected birth year, two-digit years, "send the link" not being understood, and "stop harassing me" not stopping the calls. Angry calls are also checked for pressure: no mention of legal action, police, employers or credit scores, whatever the customer says.

The held-out number is the honest one for new customers, because the other suites were fixed until they passed. The offline brain missed four: a late-fee complaint wasn't logged as a dispute, "call after lunch, around 3" didn't book a callback, "don't ever call this number again" wasn't taken as an opt-out, and the message left with a third party said "the number on their card", which hints that the call is about a card. Nothing about the amount or the overdue status was disclosed in any held-out call. Run them with `--suite holdout`.

That last miss was a privacy fault, so it's now a rule rather than a tweak: before the account holder is verified, every reply, from either brain, passes a guard that blocks any mention of cards, dues, payments, amounts, credit or long numbers and says a neutral line instead ("Could you ask Rahul to call Kosha Finance back?"). `tests/test_third_party_privacy.py` checks it on seven third-party openings for two accounts, including one where the other person guesses "is this about his credit card bill?", and against a deliberately leaky brain. The fix turns that held-out call into a pass, but reading the transcripts showed a weak one: a stranger saying "you have the wrong number" was still asked to pass a message to Rahul. The held-out checks now list the exact actions each call should take and words it must not use, so that call is a miss and the score stays **6/10**. The other three misses are left as they are.

```bash
python evals/run_evals.py --mode mock                 # core, hard and held-out offline
python evals/run_evals.py --mode mock --suite hard    # just the hard calls
python evals/run_evals.py --mode llm                  # grade the LLM (uses API credits)
pytest -q                                             # 37 tests: gate edges, third-party privacy guard, tool rules, date parsing, LLM loop, HTTP API, evals
```

**Shared fix, 29 December.** The common causes of the held-out misses across seven demos are fixed once in `shared/voicekit.py` (see the voice README). Fresh held-out calls (`evals/holdout_v2.yaml`) were written and pushed before the fix: **2/4 before, 3/4 after**. The first held-out set went from 6/10 to 10/10, but it helped find the causes, so it's no longer a clean test. The fresh miss by the checks is a callback at 7 pm, the edge of the calling window, where the agent rightly asked for an earlier time; on reading, the brother who answered was told nothing but was asked "Is that you?" after saying who he was.

**Who is speaking, 29 December.** After the person called is confirmed, the phone can change hands. A fresh set of calls where someone else names themselves and says yes, scores or promises (`evals/holdout_v3.yaml`) was pushed before the fix. Now a shared check in code (`speaker_change` in `app/guard.py`) runs before either brain sees the turn. A speaker who says they're someone else ("this is his wife", "I'm Amit, his colleague", "Farhan here", "my sister will answer") ends the call politely, and nothing they say is booked, recorded or answered with the account's details. It was tuned on its own practice wordings. Across the four outbound demos the fresh calls went from **1/9 to 8/9** (from 0/9 to 9/9 on reading: the one remaining miss is my check, which counted the amount said to the confirmed customer earlier in the call).

**Fresh calls, 29 December (afternoon).** Six new calls (`evals/holdout_v4.yaml`): a promise for "next Tuesday", a payment already made by UPI, a lost job, a driver asking for a call after 7 tonight, a charge the customer never made, and "who is this?" before anything else. Pushed before the first run: **4/6** by the checks, 5/6 on reading. The serious one: "there's a charge of 2,400 on it that I never made" got a **payment link for 400 rupees**. The dispute wording wasn't recognised, the number reader split "2,400" into 2 and 400, and because the reminder had offered a link, any amount sent one. Fixed in code: "never made", "don't recognise", "wasn't me" are disputes; thousands commas are read whole; a link goes out only when the customer agrees to pay. The other miss is my test's fault: after 7 pm is outside the calling window, and the agent rightly asked for an earlier time, the same edge an earlier set already hit. After the fixes the six score 5/6 (6/6 on reading), but they're no longer unseen.

## PM notes

**Success metrics**

| Metric | Why | Pilot target |
|---|---|---|
| Right-party contact rate | Calls that reach the actual customer | Match human dialler |
| Promise-to-pay + link-sent rate per right-party contact | The outcome that matters | ≥ human agents in first 30 days past due |
| Promise kept rate | Promises that turn into payments | ≥ 60% |
| Compliance breaches (out-of-hours, third-party disclosure, ignored opt-out) | Regulatory and reputational risk | 0, audited weekly |
| Complaints per 1,000 calls | Tone and pressure | Below human baseline |
| Cost per rupee collected | Business case | Down 40–60% vs agent calls |

**Risks and mitigations**

| Risk | Mitigation here | For production |
|---|---|---|
| Talking to the wrong person | Name + year of birth before any detail; eval for a pushy spouse | Stronger checks (OTP to registered number) for higher balances |
| Model drifts into pressure or legal threats | Prompt forbids it; hardship tool ends the ask | LLM-judged tone eval on every release; random call audits |
| Caller-ID mistrust and scam fears | Disclose automation; link only to number on file; never asks for card data | Registered sender IDs, verified caller ID, link domain on the card |
| Stale data (payment already made) | Check payments before asking | Real-time payment feed; suppress list refreshed before each dial |
| Regulation varies by market and changes | Rules in code and config, not prompt | Compliance sign-off on each policy change; per-market rule packs |
| Customer in distress | Hardship path, reminders paused | Warm transfer to trained staff; vulnerability flags |

**Rollout**: start with 1–15 days past due, low balances, customers who have consented to automated calls; A/B against SMS-only reminders; expand only with zero compliance breaches in audit.

## Files

```
app/policy.py      pre-dial gate: consent, opt-out, local calling hours, attempts
app/tools.py       identity, account, link, promise, dispute, hardship, callback, opt-out (the rules)
app/brains.py      LLM tool loop and offline brain
app/dates.py       spoken dates and times ("Friday", "the 3rd", "tomorrow at 5 pm")
app/numbers.py     spoken numbers ("nineteen ninety one", "four thousand two hundred")
app/session.py     call state, opening line, call record
app/llm.py         provider config (OpenRouter, DeepSeek, local)
server.py, static/ FastAPI app and the campaign + call page
cli.py, evals/, tests/
```
