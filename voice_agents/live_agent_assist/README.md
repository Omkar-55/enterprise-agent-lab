# 🎧 Live Agent Assist

A co-pilot for a human contact-centre agent. It listens to the call as it is transcribed, line by line, and puts prompts on the agent's screen at the moment they matter: the knowledge article for what the customer just asked, the disclosures this kind of call requires (and a nudge if the agent starts closing without them), vulnerability signals, complaints that must be logged, rising anger, card numbers read out on the line, and dead air. When the call ends it writes the summary and wrap-up code and lists what's still open.

![A replayed call: knowledge cards, a vulnerability flag, the must-say checklist and captured fields](docs/screenshot.png)

The company is fictional (Brightpath Energy, an electricity and gas supplier). Runs with **no API key**; with a key, intents are detected and summaries written by an LLM through **OpenRouter** or **DeepSeek**.

## Who it's for

| | |
|---|---|
| **Users** | Human agents on a regulated support line |
| **Buyer** | Head of contact centre / compliance lead at a utility, telco, bank or insurer |
| **Job to be done** | Fewer compliance misses and repeat calls, shorter after-call work, and new agents who perform like experienced ones |
| **Why it's hard** | Prompts must arrive mid-call, in milliseconds, and be right; a noisy assist panel gets ignored within a week |

## What it does on each line

| Prompt | Triggered by | Rule it enforces |
|---|---|---|
| Customer need + knowledge cards | What the customer says (keyword or LLM intents), BM25 over the knowledge base, limited to the need's articles | Agent sees the right article without searching |
| "Must say on this call" checklist | The need, from `playbook.yaml` | Ticks off when the agent says it; final reading on a move, affordability and plan terms on a payment plan, 14-day cooling-off on a sale |
| "Before you close" | The agent says "anything else?" or "thanks for calling" with items unticked | Catches the miss while the customer is still on the line |
| Vulnerability | Medical equipment, age or health, hardship, bereavement | Shows what to do; never registers anyone (that needs the customer's consent) |
| Complaint | Dissatisfaction words | A complaint must be logged with a reference on this call; clears when the agent gives the reference |
| Escalation risk | Three falling negative customer turns, or abuse | De-escalation guidance |
| Card number | 13 to 19 digits from either side | Masked in the stored transcript; the agent is told to send a secure payment link |
| Dead air | 20 seconds without speech | Tell the customer what you're doing |
| CRM fields | Account number, meter reading, PIN code, move date, amounts, using what the agent just asked for to label a bare number | No retyping |

## Quick start

```bash
cd voice_agents/live_agent_assist
pip install -r requirements.txt

uvicorn server:app --port 8007          # http://localhost:8007 in Chrome or Edge
python replay.py bill_dispute_complaint # watch a recorded call in the terminal
python evals/run_evals.py               # replay every call (core, hard, held-out), clean and with speech-to-text noise
pytest -q                               # 14 tests
```

In the browser, **Play recorded call** reads the call aloud with two voices while the prompts appear; **Start live call** lets you speak as the agent or the customer through the mic (or type), so you can try your own wording.

For an LLM: `cp .env.example .env` and set `OPENROUTER_API_KEY` or `DEEPSEEK_API_KEY`; then pick "LLM intents" on the page or run `python evals/run_evals.py --detector llm`. **The LLM intent detector and LLM summary have not been run on a live model yet**; they are tested against a fake client.

## Evals

Seven recorded calls (moving home, payment difficulty with medical equipment, bill dispute that becomes a complaint, outage with a fallen wire, a sale where the card is read out, bereavement, an abusive caller). Each lists the prompts that must fire and by which line, and the prompts that must not fire at all. Each call is also replayed with simulated speech-to-text noise: lowercase, no punctuation, fillers like "um" dropped into sentences and numbers.

| Set | Replays passed | Prompts on time | False alarms |
|---|---|---|---|
| 7 recorded calls, clean and noisy (the engine was built against these) | 14/14 | 100% | 0 |
| 6 hard calls, clean and noisy: interruptions, mishearing, anger | 12/12 (interruption 4/4, mishearing 4/4, angry 4/4) | 100% | 0 |
| 6 development calls, clean and noisy: new wordings for every need, written to widen the engine | 12/12 (13% of prompts before the change) | 100% | 0 |
| First held-out set, 2 calls (seen while the patterns were written, so no longer a clean test) | 4/4 (was 0/4) | 100% (was 46%) | 0 |
| **Fresh held-out set, 4 calls, clean and noisy** (written after the change, run once, never tuned on) | **2/8** | **44%** | 0 |

The hard calls are in `calls_hard/`:

- **Interruptions:** the customer talks over the tariff explanation, so the disclosure arrives in pieces; a second need comes up just as the agent says goodbye.
- **Mishearing:** "cooling of period" for cooling-off, "four one oh two um double three eight seven" for an account number, fillers inside required phrases.
- **Anger:** a fourth call about the same bill with no swear words at all, and the opposite case, "no problem, I'm not angry, just confused", which must raise nothing.

Their first run passed 5/12. It exposed four general gaps, now fixed: speech fillers splitting a required phrase, the common off/of mishearing, frustration that shows as repeat contact rather than angry words, and a meter reading not being captured when the agent asked "read me your meter". That last fix also lifted the held-out calls from 36% to 46% of prompts on time; the held-out calls themselves were not used for any change.

Speed: p95 about 1 ms per line offline, so the assist is never the bottleneck.

The fresh held-out row is the real result. To widen the engine, each need, disclosure and vulnerability in `playbook.yaml` gained broader `patterns` (families of wordings, such as any "spread / split / pay in parts" for trouble paying) alongside its exact phrases, built on six new development calls in `calls_dev/`. That took the development calls from 13% to 100% of prompts on time with no false alarms. On four new held-out calls it got 44%: it caught the power cut with dialysis at home in full and moving home late, but missed "we've sold our house", "can't clear the dues in one go" with "my shop shut down", and "you've charged us 4,300 rupees" for a locked flat, plus every checklist item that hangs on those needs.

The conclusion is plain: hand-written patterns don't carry a live assist to new callers. Precision is perfect (no false alarms anywhere), recall on unseen wording isn't. That's what the LLM intent detector is for, and `--detector llm` measures it on the same sets; until it has been run, this demo isn't one of the voice folder's featured picks.

## PM notes

| Metric | Why |
|---|---|
| Disclosure misses per 100 calls, before and after | The compliance case; QA sampling finds these weeks later |
| Prompt acceptance rate (cards opened, nudges acted on) | The leading indicator that agents trust the panel |
| False alarms per call | Above about one a call, agents stop looking |
| After-call work time | Summary and wrap-up code should cut it sharply |
| Complaints logged vs complaints expressed | Regulators audit exactly this gap |

**Tradeoffs**: precision over recall by design, because a wrong prompt costs more trust than a missed one; the checklist nudges at the close, not every line, so it doesn't distract mid-conversation; the engine never takes an action itself (no auto-registering vulnerable customers, no auto-logged complaints), it tells the agent.

**Next**: run both intent detectors on a few hundred real, consented transcripts; stream from a telephony platform's real-time transcription instead of the browser; per-agent coaching report from the events; feed the call-quality scorer in this folder with the same transcripts.

## Files

```
playbook.yaml       needs, required disclosures, vulnerability, complaint and sentiment rules
kb.yaml             knowledge articles
app/engine.py       the live engine and the two intent detectors
app/entities.py     spoken numbers, CRM fields, card masking
app/retrieval.py    BM25 knowledge search
app/summary.py      wrap-up code, template and LLM summaries
calls/              recorded calls with expected prompts (calls/holdout_v2/ is never tuned on; calls_dev/ holds the development calls)
calls_hard/         interruptions, mishearing and anger
server.py, static/, replay.py, evals/, tests/
```
