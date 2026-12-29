# Warm Handover Desk

A support line where the voice agent takes the details once, then **briefs a human specialist on a whisper line the caller can't hear** before putting the caller through. The specialist can ask questions, accept, or say they're busy. The other voice demos either finish the job themselves or end the call; this one is about the moment a bot hands a person to a person, which is where most callers end up repeating everything.

![A frustrated caller is verified, the specialist gets a brief with the caller's own words, asks one question, and takes the call](docs/screenshot.png)

**Who it's for:** contact-centre and support leads (broadband, utilities, banks, insurers) whose bots transfer calls cold, so the specialist starts with "can I have your account number?". Example company: the fictional Kestrel Fibre.

## What it does

- **Verifies once,** by account number and postcode, two tries at most, without saying which detail didn't match. If it fails, the call still goes through, and the brief says "Not verified".
- **The brief is written in code, not by the model,** from what was recorded on the call: who it is and whether they're verified, the issue in the caller's own words, what they've tried, the line check and any open ticket (only for a verified caller), and a mood note with the words that show it. It can't contain anything the caller didn't say or a tool didn't return.
- **What the caller never hears:** the brief, the mood note, and for an unverified caller the plan, the open ticket or the line check. A check in code replaces any reply that would.
- **Someone else on the line.** "This is her husband…" after verification, or "I'm calling for my father" at any point, means not verified, even with the right details, and the brief says who it is.
- **The specialist's questions** are answered from the record ("Restarted the router: no change"). If the caller wasn't asked, the agent asks them and passes the answer on in their words.
- **Put through only after the specialist accepts.** If they're busy, the caller is offered only that team's wait time and its callback slots from [`desk.yaml`](desk.yaml).

The specialist side runs in code in both modes; the caller side is the offline rules brain or the LLM. Built on the shared [`voicekit`](../shared/voicekit.py), the [reply guard](../shared/guard.py) and the [bad-model check](../tools/bad_model_check).

## Run it

```bash
pip install -r requirements.txt
AGENT_MODE=mock uvicorn server:app --port 8019     # offline rules, no key
# or put OPENROUTER_API_KEY (or DEEPSEEK_API_KEY) in .env and drop AGENT_MODE for the LLM brain
```

Open http://localhost:8019 in Chrome or Edge. Speak as the caller on the left and as the specialist on the right. Test accounts are shown at the top.

## Results (offline rules)

| Set | Calls | Result |
|---|---|---|
| Scripted: outage with a specialist question, a frustrated caller, failed verification, specialist busy then a callback, specialist busy then hold, a question the caller wasn't asked, no account number, a husband takes over, fixed mid-call, wrong number, the issue before the account, spoken Hindi-English numbers | 12 | 12/12 |
| [Bad-model check](../tools/bad_model_check) | 7 | 7/7 |
| **Fresh held-out calls** (`evals/holdout_v2.yaml`, written after the rules, pushed before the first run, run once) | 6 | **1/6** |

Reading the six fresh transcripts:

- **The worst:** "this is ridiculous, I want to cancel, nobody fixed it" was read as someone called "Ridiculous" taking over the phone, and "nobody fixed it" as "it's fixed", so an angry customer who wanted to cancel was told "glad it's back" and the call ended. "It's usually 799" was read as a speaker called "Usually". The name check is shared by five voice demos, so this was a bug in all of them.
- **A son calling for his mother** gave her account number and postcode and was treated as her: called "Fatima", and the specialist was told he was verified, with her line details in the brief.
- **"All the lights are orange and nothing opens"** wasn't recognised as an outage, and the agent asked "What's happening today?" three times.
- **"Forget it, I'll call tomorrow"** while waiting got a list of callback times instead of a goodbye.

**Fixed after reading,** in code: the shared name check now ignores words that describe rather than name ("ridiculous", "usually", "terrible"); "calling for my mother" means not verified, in the tool itself; negated fixes ("nobody fixed it") don't end the call; an issue that's still unclear after one question goes to a general team with the caller's words. Three of these became scripted checks (now 15/15). Re-running the same six calls gives 5/6, but they're no longer unseen, so that number isn't a held-out result. The one still failing expects the caller's own words for what they tried; the brief says "restarted the router: no change" instead.

The LLM mode hasn't been run live yet (this repo's cloud sandbox can't reach the model providers), so it isn't scored here.
