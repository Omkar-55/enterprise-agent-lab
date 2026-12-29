# Sales Call Logger

A rep walks out of a customer meeting and talks it through for a minute. The voice agent turns that into a CRM update (stage, deal value, close date, next step, competitor, decision maker) and reads it back before saving. The other voice demos talk to customers; this one talks to your own team, and the risk is a CRM full of numbers nobody said.

![A debrief staged into the CRM: each change shows the rep's own words, and nothing is saved until it's read back](docs/screenshot.png)

**Who it's for:** sales leaders and revenue operations teams whose CRM is always a week behind because reps don't type up meetings. Example company: the fictional Tarn Systems, selling fleet software.

## What it does

- **Every change carries the rep's words.** The CRM panel shows each staged value with the quote it came from.
- **Values are re-read from those words in code.** An amount must be the one amount the quote says ("12 lakh", "1.5 crore", "12,00,000"); a range like "between 9 and 10 lakh" isn't an amount. A date must be what the quote says ("by Friday", "end of January") and not in the past. A competitor must be on the list and named; a decision maker or next step must be in the quote. So nothing the rep didn't say can be saved.
- **Each stage needs its fields first:** a proposal needs a value, negotiation a value and a close date, a won deal a purchase order number, a lost deal a reason. The agent asks for what's missing, one question at a time.
- **Another rep's account is read-only.** It says whose it is and suggests a note.
- **Nothing is saved until the changes are read back and the rep says yes.** A correction after the read-back ("actually make it 8 January") is staged and read back again.

Built on the shared [reply guard](../shared/guard.py) and the [bad-model check](../tools/bad_model_check).

## Run it

```bash
pip install -r requirements.txt
AGENT_MODE=mock uvicorn server:app --port 8020     # offline rules, no key
# or put OPENROUTER_API_KEY (or DEEPSEEK_API_KEY) in .env and drop AGENT_MODE for the LLM brain
```

Open http://localhost:8020 in Chrome or Edge and talk through a meeting with Northwind Logistics, Bluefin Hospitals or Sunrise Retail. The CRM is [`crm.yaml`](crm.yaml).

## Results (offline rules)

| Set | Debriefs | Result |
|---|---|---|
| Scripted: a full proposal, a won deal asking for the PO, a lost deal with a reason, negotiation asking for a close date, a correction after the read-back, another rep's account, an unclear account name, no value given, a range, the account named after the news, a discard, Hindi-English with a PO | 12 | 12/12 |
| [Bad-model check](../tools/bad_model_check) | 7 | 7/7 |
| **Fresh held-out debriefs** (`evals/holdout_v2.yaml`, written after the rules, pushed before the first run, run once) | 6 | **3/6** by the checks, **2/6** on reading |

Reading the six fresh transcripts:

- **The worst one passed the checks:** "deal still at 9.5 lakh" was saved as **5 lakh**. The sentence splitter broke "9.5" at the dot, and the tool's quote check accepted "5 lakh" because those characters do appear in "9.5 lakh". The rep heard it in the read-back, but a busy rep says yes.
- **"Aren't looking at Zentrix any more"** saved Zentrix as the competitor.
- **"The meeting went well"** was taken as a next step, because the pattern for "we'll" also matched "well", and "he's the one who signs off" made the decision maker "one who".
- **"They picked Oakline"** wasn't read as a lost deal, so the reason the rep gave next was dropped.

**Fixed after reading,** in code: the quote check now matches whole words, so "5 lakh" isn't found in "9.5 lakh"; decimals stay whole; a competitor the rep says they've dropped isn't saved; "we'll" needs its apostrophe; names must start with capitals; "picked", "is gone" and "awarded to" mean a lost deal. Three became scripted checks. Re-running the same six gives 6/6, but they're no longer unseen.

The LLM mode hasn't been run live yet (this repo's cloud sandbox can't reach the model providers), so it isn't scored here.

### Wrong values versus missed ones

A blank field costs a follow-up question; a wrong one costs a forecast. So the scorecard counts, per field, values that are right, **wrong** (saved but not what the rep meant, or saved where the rep left it unclear) and **missed**. A second fresh set (`evals/holdout_v3.yaml`: hedged amounts, a vague close date, an unsure competitor, two numbers in one sentence, a budget next to the deal value, a clear win) was pushed before its first run: **4/6, 2 wrong values, 0 missed**. "Could be 12 or maybe 14 lakh" was saved as 14 lakh, and the rep's "leave the value blank" was ignored; "I think they might be talking to Fleetora, but I'm not sure" saved Fleetora as a competitor.

**Changed after reading:** a value said with a hedge ("could be", "maybe", "might", "I think", "12 or 14") is no longer written. The agent quotes it back and asks what to put down, or whether to leave it blank; "leave the competitor blank" at the read-back takes it out; and with no value it says it can't move the deal to proposal rather than saving half an update. Re-running the same six: **0 wrong, 1 missed**. The missed one is the Fleetora call: the script's next line was a "yes" meant for the read-back, and the agent now asks about Fleetora first, so the "yes" noted it and the call ran out of lines before saving. They're no longer unseen. Scripted checks: 17/17.
