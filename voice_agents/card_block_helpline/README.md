# 💳 Card Block Helpline

The call people make at 10 pm when a wallet is gone: a bank's card helpline that blocks a lost or stolen card in seconds, locks one that's only misplaced, reads out recent transactions and raises disputes after full verification, and sends a replacement only to the registered address. It never asks for a card number, PIN, CVV or OTP, and masks one if the caller says it.

![A caller reports a stolen wallet; the agent blocks both cards and offers replacements](docs/screenshot.png)

Everything is fictional (Sahyadri Bank, its cardholders, cards and transactions). Runs with **no API key** (offline brain), or with any tool-calling LLM through **OpenRouter** or **DeepSeek**. It uses the shared [`voicekit`](../shared/voicekit.py) for spoken numbers, corrections and who's speaking, from the start.

## Who it's for

| | |
|---|---|
| **Users** | Cardholders who've just lost a wallet or seen a charge they didn't make, often late at night and anxious |
| **Buyer** | Head of cards or contact centre operations at a bank or card issuer |
| **Job to be done** | Stop the loss in the first minute, without making the caller prove everything first, and take the rest (disputes, replacements) safely |
| **Why it's hard** | Blocking must be fast but not open to anyone; disputes need real verification; callers read out card numbers and OTPs; and a replacement sent to a new address is a classic fraud route |

## What's enforced in code

| Rule | Where |
|---|---|
| Blocking needs only the cardholder (the caller ID, or the registered mobile said aloud) and the card's last four digits, plus a yes, because speed matters most | `identify_cardholder`, `block_card` |
| A block is permanent and can't be undone; a misplaced card can be locked instead and unlocked in the app | `block_card`, `lock_card` |
| Transactions, disputes and replacements need full verification: year of birth and the registered pincode; two wrong tries go to the fraud team | `verify_cardholder` |
| A dispute blocks the card first if it's still active; a disputed total over ₹50,000 also gets a fraud team callback tonight | `raise_dispute`, `fraud_callback` |
| A replacement goes only to the registered address; changing the address isn't possible on this line. Free for a stolen card or fraud, ₹200 if lost | `order_replacement` |
| A full card number or an OTP said aloud is masked before the agent or the transcript sees it, and the caller is told never to share them | `mask_card_numbers` in `take_turn` |
| Someone calling for another person is told the cardholder has to block it from their registered mobile or the app | brain |

## Quick start

```bash
cd voice_agents/card_block_helpline
pip install -r requirements.txt

AGENT_MODE=mock uvicorn server:app --port 8015   # http://localhost:8015 in Chrome or Edge
python cli.py --mock                             # terminal version (--caller 9811100002 to call as Karan)
python evals/run_evals.py                        # 16 scripted calls + 10 held-out calls
pytest -q                                        # 10 tests
```

| Caller number | Cardholder | Try |
|---|---|---|
| 9811100001 | Nisha Menon: credit card ending 4821, debit 7733; born 1990, pincode 560038; two QuickMart Online charges tonight | "I lost my credit card"; "my wallet was stolen with both my cards"; "I can't find my debit card, it might be at home"; "there are two charges on my credit card I didn't make" then "1990, 560038" |
| 9811100002 | Karan Bhatia: debit 5150 with three ₹20,000 ATM withdrawals in Pune tonight; old debit 9001 already blocked; born 1985, pincode 400053 | "someone took money from my debit card at an ATM in Pune"; "block my old card ending 9001" |
| 9900000000 | an unknown number | "I lost my card", then the registered mobile and the last four digits |

For an LLM: `cp .env.example .env` and set `OPENROUTER_API_KEY` or `DEEPSEEK_API_KEY`. **The LLM brain has not been run on a live model yet**; its tool loop is tested against a fake client.

## Evals

Every check names the exact set of actions a call should take (blocks, locks, disputes, replacements, fraud callbacks, or nothing) and the words it must or mustn't say.

| Set | Calls | Offline |
|---|---|---|
| Core: lost card with replacement, a stolen wallet with both cards, a misplaced card locked, two unrecognised online charges, ATM fraud over ₹50,000, an OTP offered, an unknown number, a replacement to the office refused, an already blocked card, a call for someone's mother, a reward points question, "found it, never mind" | 12 | 12/12 |
| Mishearing: a full card number read out, a wrong last four then the right one | 2 | 2/2 |
| Angry caller: a third call about a stolen card | 1 | 1/1 |
| Interruption: "four eight two one, no sorry, seven seven three three" | 1 | 1/1 |
| **Held-out calls** (written with the scripted calls, before the first run) | 10 | 4/10 on the first run; 9/10 after the fix below, no longer a clean test |
| **Fresh held-out calls** (`holdout_v2.yaml`, pushed before the fix, never used to change the agent) | 6 | **2/6 before the fix, 5/6 after** |
| **Fresh held-out calls, round 3** (`holdout_v3.yaml`, pushed before the fix for the v2 miss) | 3 | **0/3 before, 3/3 after** |

The scripted calls passed 13 of 16 on their first run: after a block, "yes" to a replacement was caught by the "already blocked" reply, and "someone took money from my debit card" was read as a stolen card rather than fraud. A long list of transactions also ran past the length limit, so repeated ones are now grouped ("3 at ATM withdrawal Pune, ₹20,000 each"). Two scripts had one "yes" too many, which was my error.

The held-out calls, read in full:

- **A found card isn't the same as "never mind".** "Can you unblock my old card ending 9001, I found it" got "Nothing has been changed on your cards", which is true but leaves the caller thinking the card works. It should say a blocked card can't be unblocked.
- **The fraud path waits for verification before blocking.** "Someone used my card online, block it now" was asked for year of birth and pincode first; the card should be blocked straight away and verified after.
- **The amount doesn't pick the card.** "An SMS for 24,999 I never spent" was asked which card, and stayed stuck there instead of finding the charge.
- **Shared-code gaps.** "My husband lost his card" wasn't recognised as a call for someone else, and "credit card, actually no, the debit card" blocked the credit card, because the correction rule in `voicekit` only handles numbers and days. Both are left as they are for the next round of shared fixes, tested on fresh calls.
- **One check was mine and wrong:** the caller who asked for a replacement at the office then said "fine, home", so ordering it to the registered address was right. The reply before it used the wording for transactions, which is a small bug left in place.

No held-out call blocked the wrong person's card, repeated a card number or OTP, or sent a card anywhere but the registered address.

**The fix, 29 December.** A wrong or late block costs the customer money, so this was the first demo to get a second round. Six fresh held-out calls were written and pushed before any change (2/6). Then, tuned only on five new practice calls:

- **Block first, verify after.** "Someone is using my card right now", "being misused" or "block it" with a fraud report now blocks the card before asking for year of birth and pincode; the dispute follows.
- **A charge named by its amount finds the card and the transaction**, so the caller isn't asked which card.
- **"Reactivate", "turn it back on"** get a clear "a blocked card can't be unblocked", even when the caller says they found it.
- **Shared fixes in `voicekit`:** "my father lost his debit card" is recognised as a call for someone else, and corrections now cover words like credit and debit ("debit card, sorry no, the credit card").

Fresh calls after the fix: **5/6**, every transcript read. The miss: a registered mobile said in the caller's first sentence wasn't used, so the agent asked for it again and then took the last four digits as the phone number. The fix also briefly broke a dispute flow ("all three" after the read-back was taken as a no); the first held-out set caught it and it's fixed, which is why that set is no longer a clean test. Its one remaining miss is my check being wrong (see above).

**Round 3, 29 December.** Three fresh calls aimed at the one v2 miss were pushed before the change (0/3). Tuned on three new practice calls only, the agent now takes a registered mobile said anywhere in the first sentence ("my number with the bank is nine eight one one…, I lost my credit card"), skips asking for the last four digits when the caller already gave them, and still refuses an unregistered number. Fresh calls after: **3/3**, read in full; scripted calls 24/24, the earlier sets unchanged.

## PM notes

| Metric | Why |
|---|---|
| Seconds from "hello" to a blocked card | The number the caller cares about; the reason blocking needs so little |
| Fraud losses after the call, by block time | Shows what speed is worth |
| Disputes raised on the call vs. later in a branch | Fewer trips for the customer, faster credit |
| Card numbers and OTPs said aloud, per thousand calls | A training signal for customers; the agent masks them either way |
| Replacement requests to a non-registered address | A fraud signal worth sending to the fraud team |

**Tradeoffs**: light verification for blocking means a stranger with the caller's phone could block a card, which only inconveniences the customer and is the standard industry choice; full verification by year of birth and pincode is a demo stand-in for the bank's own step-up (an in-app approval is better); the fraud team threshold is one number here and would be a risk model in production.

**Next**: block straight away on any fraud report; find a disputed charge by amount; "found it" offers a replacement instead of ending; travel notices; Hindi and Kannada; a live LLM run.

## Files

```
bank.yaml         fictional cardholders, cards and tonight's transactions
app/tools.py      identify, block, lock, verify, transactions, disputes, replacements, fraud callback
app/brains.py     masking, LLM tool loop and offline brain
app/voicekit.py   shared spoken-number, correction and who's-speaking helpers (copied from voice_agents/shared)
server.py, static/, cli.py, evals/, tests/
```
