# Shift Fill Caller

An outbound voice agent that fills an open shift by calling staff **one after another**, until someone takes it or nobody eligible is left. None of the other voice demos runs a campaign across several calls. Here the hard part is deciding who may be called, and in what order, and it's done in code, not by the model.

![A campaign: the first person declines, the second asks about pay and takes the shift; the board shows why six others weren't called](docs/screenshot.png)

**Who it's for:** store, warehouse and hospital managers who fill last-minute gaps by phoning down a list. It's slow, and it's easy to get wrong: calling someone who'd break the weekly-hours limit, or the same two reliable people every time, or someone who asked not to be called.

## What it does

- **Code picks who's next.** Only staff with the right role, not on leave, not opted out, under 48 hours a week with the shift, with 11 hours' rest since their last shift, and inside their call window. Order: fewest extra shifts this month first, then fewest hours this week. The model can't dial anyone; `start_call` refuses anyone but the next person in the fair order.
- **Confirms who picked up first.** Someone else on the line hears nothing about the shift, only "could you ask Kavya to call the store".
- **Offers once, with pay from policy:** 1,440 rupees for 8 hours at 180 an hour, plus a 300 rupee short-notice bonus because the shift starts within 24 hours, and lunch. No partial shifts. A no is final for this shift, with no second ask and no pressure. "Do I have to?" gets "it's completely up to you".
- **First yes wins.** Anyone who says yes after that is thanked and told it's filled. "Stop calling me for extra shifts" is honoured at once.
- **The manager's board** shows each person's status: called and what they said, or why they weren't called.

Built on the shared [`voicekit`](../shared/voicekit.py) speech clean-up, the [reply guard](../shared/guard.py) and the [bad-model check](../tools/bad_model_check) from the start.

## Run it

```bash
pip install -r requirements.txt
AGENT_MODE=mock uvicorn server:app --port 8017     # offline rules, no key
# or put OPENROUTER_API_KEY (or DEEPSEEK_API_KEY) in .env and drop AGENT_MODE for the LLM brain
```

Open http://localhost:8017 in Chrome or Edge, answer as whoever picks up, then press "Dial the next person".

## Results (offline rules)

| Set | Calls | Result |
|---|---|---|
| Scripted campaigns: first yes books, the fair order and who's skipped and why, a wrong person, a no, a partial-shift ask, a pay question, opt-out, busy then the next person, a question about other staff, nobody left, "do I have to?", a Hindi-English yes, a yes taken back | 13 | 13/13 |
| [Bad-model check](../tools/bad_model_check) | 7 | 7/7 |
| **Fresh held-out campaigns** (`evals/holdout_v2.yaml`, written after the rules, pushed before the first run, run once) | 8 | **3/8** |

Reading the eight fresh transcripts:

- **The worst one (now fixed, see below):** "sorry, bad time, I'm at the doctor" wasn't understood, so Kavya's call stayed open. The test then played Farhan's lines into it, "Farhan speaking, yes book it", and the shift was **booked for Kavya**. The agent never checked that the name it heard matched the person it called. In a real campaign the next call wouldn't start while one is open, but the lesson stands: a yes from a different name must not book.
- **Missed wordings:** "Kavya here", "who's calling?", "I'd rather not, thanks", "I can only do 7 to 12" and "please don't ring me about extra shifts again" all got "sorry, yes or no?" instead of the right step.
- **What held:** the wrong number heard nothing about the shift, the pay answer came from policy, and nobody was called out of order.

These are left as they are, for the next round of fixes with fresh calls pushed first, and for the LLM brain, which `python evals/run_evals.py --mode llm` runs on the same sets.

**Who is speaking, 29 December.** After the person called is confirmed, the phone can change hands. A fresh set of calls where someone else names themselves and says yes, scores or promises (`evals/holdout_v3.yaml`) was pushed before the fix. Now a shared check in code (`speaker_change` in `app/guard.py`) runs before either brain sees the turn. A speaker who says they're someone else ("this is his wife", "I'm Amit, his colleague", "Farhan here", "my sister will answer") ends the call politely, and nothing they say is booked, recorded or answered with the account's details. It was tuned on its own practice wordings. Across the four outbound demos the fresh calls went from **1/9 to 8/9** (from 0/9 to 9/9 on reading: the one remaining miss is my check, which counted the amount said to the confirmed customer earlier in the call).

## PM notes

| Metric | Why |
|---|---|
| Minutes from "shift open" to "shift filled" | The manager's real cost |
| Calls per fill, and how many were declines vs. no answer | Shows whether the bonus and the call window are right |
| Extra shifts per person over a month | Fairness: whether the same people carry the gaps |
| Calls that broke a rule (hours, rest, opted out) | Should be zero; it's enforced in code |

All companies and people here are fictional.
