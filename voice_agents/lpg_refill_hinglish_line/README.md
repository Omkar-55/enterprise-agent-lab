# 🔥 Gas Refill Line (Hindi-English)

A cooking gas refill booking line that understands how Indian callers actually talk: Hindi, English or both in one sentence, as the browser's speech-to-text writes it. The Hindi recogniser returns Devanagari ("सिलेंडर बुक करना है"), the English one returns Roman letters with creative spellings ("silinder buking kardo kal subha"), and consumer numbers get read out in Hindi digits ("chaar chaar ek shunya ..."). A small, tested language layer turns all of that into one form, and the agent replies in the caller's own mix.

![A caller not on file reads their consumer number in Hindi digits, changes the slot from morning to evening in Devanagari, and books; each caller line shows how it was heard](docs/screenshot.png)

Everything is fictional (Saraswati Gas Agency in Pune, its consumers and prices). Runs with **no API key** (offline brain), or with any tool-calling LLM through **OpenRouter** or **DeepSeek**.

## Who it's for

| | |
|---|---|
| **Users** | Households calling their gas agency to book a refill, chase a delivery or complain |
| **Buyer** | A gas distributor or oil marketing company's customer service head |
| **Job to be done** | Take refill bookings around the clock in the language people speak at home, without an IVR menu of "press 1 for Hindi" |
| **Why it's hard** | Code-mixing in one sentence, two scripts from speech-to-text, Hindi number words, and a leak call that must get safety steps before anything else |

## The language layer (`app/hinglish.py`)

| Step | Example |
|---|---|
| Devanagari to Roman, lexicon first, then a character transliterator | सिलेंडर बुक करना है → cylinder book karna hai |
| Devanagari digits | ४४१००२३ → 4410023 |
| Spelling variants folded | nahin, nai, nhi → nahi · silinder, silendar → cylinder · subha → subah |
| Spoken digits in Hindi or English, with "double" | chaar chaar ek shunya shunya do teen → 4410023 |
| Hindi number words | dhai → 2.5 · saade teen → 3.5 · paune paanch → 4.75 |
| Days and parts of the day | aaj, kal, parson, shukravar · subah, dopahar, shaam |
| Intents and reply language | book, status, leak, extra money asked, cancel, address change, price, wants a person · Hinglish or English |

No model and no network: every rule is in that file and tested. In LLM mode the model gets both what was said and the normalised reading.

## What's enforced in code

| Rule | Where |
|---|---|
| A gas leak gets the safety steps (regulator off, no switches, no flame, windows open) and an emergency ticket first, before any identification | `report_leak` |
| Caller identified by registered mobile, or by the 7-digit consumer number read out; two wrong tries go to an agency callback | `identify_consumer` |
| A refill can be booked 15 days after the last delivery, not while another booking is open, and only with KYC complete | `check_refill` |
| Booked before 2 pm: delivery tomorrow; no Sunday deliveries; the caller picks subah (9 to 1) or shaam (3 to 7) | `book_refill` |
| The 12-a-year subsidy quota decides whether a subsidy will be credited, and the caller hears it before saying yes | `check_refill`, read-back |
| Only the bill amount is payable on delivery; a request for extra money becomes a high-priority complaint | `log_complaint` |
| An order out for delivery can't be cancelled; the caller can refuse it at the door | `cancel_booking` |
| Address changes, transfers and new connections need documents: agency callback only | `request_agency_callback` |
| Replies are in the caller's mix (Roman-script Hinglish or English), never Devanagari, so an Indian English voice can read them | brain, checked by the evals |

## Quick start

```bash
cd voice_agents/lpg_refill_hinglish_line
pip install -r requirements.txt

AGENT_MODE=mock uvicorn server:app --port 8010   # http://localhost:8010 in Chrome or Edge; pick Hindi or English recognition
python cli.py --mock                             # terminal version; type Hindi, English or both
python evals/run_evals.py                        # 22 scripted calls + 10 held-out
python evals/run_nlu.py                          # the language layer on single utterances
pytest -q                                        # 15 tests
```

| Caller | Try |
|---|---|
| Sunita (can book) | "cylinder book karna hai kal shaam", "सिलेंडर बुक करना है", "gas ki badbu aa rahi hai" |
| Imran (last delivery 20 Dec) | "book a cylinder please" (too soon, can book from 4 January) |
| Meena (subsidy quota used) | "gas khatam ho gaya, cylinder chahiye" |
| Rakesh (KYC pending) | "refill book kar do" |
| Farida (cylinder out for delivery) | "मेरा सिलेंडर कब आएगा?", "booking cancel karni hai" |
| A number not on file | "cylinder book karna hai", then "chaar chaar ek shunya shunya do teen" |

For an LLM: `cp .env.example .env` and set `OPENROUTER_API_KEY` or `DEEPSEEK_API_KEY`. **The LLM brain has not been run on a live model yet**; its tool loop is tested against a fake client. The offline brain handles the phrasings in the evals and the page's examples, not open conversation.

## Evals

**Calls**: 22 scripted calls, graded on the agency's books (bookings with day, slot and subsidy; tickets; callbacks) and on the language of every reply.

| Group | Calls | Offline |
|---|---|---|
| English | book a morning slot, too soon to book, delivery status, address change | 4/4 |
| Code-mixed | "kal shaam" booking, quota used (no subsidy, said before the yes), KYC pending, unknown caller reading the number in Hindi, cancelling an order out for delivery | 5/5 |
| Devanagari | booking, leak, status, consumer number in Devanagari digits | 4/4 |
| Mishearing | "silinder buking kardo kal subha", "double four" in the number, a wrong number read twice | 3/3 |
| Interruptions | "nahi nahi, shaam kar do" at the read-back, a leak in the middle of a booking, asking the price halfway | 3/3 |
| Angry callers | delivery person asked for 50 rupees extra, "teesri baar call kar raha hoon", "bekar service, agency se baat karao" | 3/3 |

The first run passed 20 of 22: a reply switched to English after the caller read digits in Hindi, and an angry repeat caller got no apology. Both are fixed.

**Held-out calls**: 10 more calls (`evals/holdout_scenarios.yaml`), written after the agent was finished, run once and never used to change it: **8/10** under the strict checks (9/10 under the first ones). The misses: "cylinder abhi tak pahuncha nahi" isn't read as a status question (the same gap as in the held-out phrases below), and a caller told they can book only from 4 January who then says "morning" gets "Sorry, I didn't catch that" instead of a clear answer; the booking outcome was right, but the reply wasn't. Run them with `python evals/run_evals.py --suite holdout`.

**Language layer**: single utterances checked for intent, yes or no, digits, day, part of day and language.

| Set | Score |
|---|---|
| Dev (used while writing the rules) | 34/34 |
| Held-out (written before the first run, never used to change the rules) | 21/25 |

The four held-out misses, left as they are: "शुक्रवार" transliterates to "shukravaar", which the day reader doesn't know; "abhi tak pahuncha nahi" and "डिलीवरी कब होगी" aren't read as status questions; "asking money for delivery charge" isn't read as an extra-money complaint. A test only guards that the held-out score doesn't drop below 80%.

**Shared fix, 29 December.** The common causes of the held-out misses across seven demos are fixed once in `shared/voicekit.py` (see the voice README). Fresh held-out calls (`evals/holdout_v2.yaml`) were written and pushed before the fix: **3/4 before, 4/4 after**. The first held-out set went from 8/10 to 9/10, but it helped find the causes, so it's no longer a clean test. All four fresh calls passed, including "subah, nahi nahi, shaam ko" and a consumer number read in Hindi digits.

## PM notes

| Metric | Why |
|---|---|
| Share of calls that finish without an agent, by language mix | The point of the product; if Hinglish calls drop out more than English ones, the language layer is the bottleneck |
| Leak calls: seconds from first word to safety steps | Must be the first reply, every time |
| Bookings refused by rule (too soon, KYC, open booking) and how many then call again | Shows whether callers understand the refusal |
| Extra-money complaints per delivery person | The complaint callers most want acted on |
| Words the normaliser didn't recognise, from real calls | The list that grows the lexicon each week |

**Tradeoffs**: a rule-based language layer rather than a model, so it's fast, free, testable and explainable, but it only knows what its lexicon knows (the held-out misses show where). Replies in Roman script rather than Devanagari, because Indian English voices read them well and most callers read Roman Hinglish in messages anyway. Subah and shaam slots rather than exact times, because that's how agencies plan delivery rounds.

**Next**: learn new lexicon entries from unrecognised words in call logs, with a person approving each; Marathi and Tamil mixes; send the booking number by text; a delivery person's app that shows the bill amount to the customer.

## Files

```
gas.yaml               agency rules, prices, slots, fictional consumers
app/hinglish.py        Devanagari to Roman, spelling variants, Hindi numbers and digits, days, intents, reply language
app/tools.py           identification, refill rules, booking, status, cancel, leak, complaints, callbacks
app/brains.py          LLM tool loop and offline brain (replies in the caller's mix)
evals/scenarios.yaml   22 calls · evals/nlu_dev.yaml, nlu_holdout.yaml   single utterances
server.py, static/, cli.py, tests/
```
