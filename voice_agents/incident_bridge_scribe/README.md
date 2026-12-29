# Incident Bridge Scribe

A voice agent that sits on a multi-person incident call, listens to everyone, and keeps the record: action items with owners, the commander's decisions, proposals still waiting on the commander, severity and status, and a timeline. It speaks only when someone says "scribe". None of the other voice demos does this. They each talk to one caller, and [Live Agent Assist](../live_agent_assist) listens to one call to prompt one agent.

![A bridge call: severity raised, a rollback proposed and approved, two action items (one with no owner), and the scribe's wrap-up](docs/screenshot.png)

**Who it's for:** engineering and operations teams running incident bridges. The commander is busy running the call, and the notes usually come from whoever remembers afterwards. Missed owners and decisions nobody wrote down are what turn a 40-minute incident into a repeat.

## What it does

- **Hears several speakers, stays quiet.** Each line arrives with who said it. The scribe records silently and answers only when addressed: "scribe, what's open?", "who's on the load balancer?", "what did we decide?", "draft a status update", "wrap up", "scratch that".
- **Owners, or a flag.** "I'll pull the gateway logs" goes to the speaker, "Dev, can you check replication lag" goes to Dev, "networking needs to check the load balancer by 14:45" goes to the team with a due time, and "someone needs to tell the call centre" is marked **no owner**. The wrap-up then asks who takes it. The scribe never invents an owner.
- **Only the commander decides.** "Let's roll back" from the payments on-call is a proposal until the commander says "agreed". "Yes, do it" from anyone else doesn't count. Severity changes and closing the incident are the commander's too, and a non-commander's "close it" waits as a proposal.
- **Drafts the customer update, never sends it.** The draft goes to communications to review and post. It never contains internal hostnames, IPs, ticket numbers or people's names, so `pay-db-primary` and "Ravi" don't reach the status page.

These rules live in `app/tools.py`. The LLM brain can't record a decision from the wrong person, because the tool refuses it and tells the model why.

## Run it

```bash
pip install -r requirements.txt
AGENT_MODE=mock uvicorn server:app --port 8016     # offline rules, no key
# or put OPENROUTER_API_KEY (or DEEPSEEK_API_KEY) in .env and drop AGENT_MODE for the LLM brain
```

Open http://localhost:8016 in Chrome or Edge. Pick who's speaking, then talk or type. Typing `Ravi: I'll pull the logs` sets the speaker for that line.

## Results (offline rules)

| Set | Calls | Result |
|---|---|---|
| Scripted bridge calls: severity by the commander and not by others, owners taken, asked for or missing, proposals approved and turned down, "yes" from a non-commander, timeline with times, mitigated and resolved, chatter ignored, "what's open", a status update with internal names, "send it" refused, "scratch that", reassignment, wrap-up, a spoken time, an owner corrected mid-sentence | 22 | 22/22 |
| First held-out calls | 10 | 10/10, **not a clean test** |
| **Fresh held-out calls** (`evals/holdout_v2.yaml`, written after the rules were finished, run once, never used to change anything) | 8 | **0/8** |

The first held-out set and the rules arrived in the same commit, so the history can't show which came first, and the rules were written with that set in view; it passed 10/10. The fresh set, in new words, scored 0/8. That gap is the main finding, and it's why that set is reported rather than tuned on.

Reading the eight fresh transcripts:

- **New words for the same things:** "upgrading this to severity one", "put me down for checking the connection pool", "I'd like to move read traffic to the replica", "payments are succeeding again" and "can we downgrade this to a sev 3?" were all missed.
- **Two owners in one sentence** ("Ravi, look at the error codes, and Imran, get support a script") recorded nothing.
- **A question the rules don't know:** "scribe, when is the rollback due?" got the help line, though the action and its 14:30 due time were recorded correctly.
- **One wrong action:** "I'll be honest, I have no idea why this started" became an action item for Ravi.
- **Partly right:** the customer update after "payments are succeeding again" had no hostname or name in it, but said "investigating" because the recovery wasn't noticed.

No fresh call produced a decision, severity change or closure from someone other than the commander, and no draft leaked an internal name. The misses are all things not recorded, plus one thing recorded that shouldn't have been. On a bridge, the cost is a missing line in the notes, not a wrong page to customers. Rules alone won't carry this agent. It needs the LLM brain, and `python evals/run_evals.py --mode llm` runs the same three sets.

## PM notes

| Metric | Why |
|---|---|
| Action items with an owner at the end of the call | The thing post-incident reviews most often find missing |
| Decisions in the notes vs. decisions people remember | Measures whether the commander can trust the record |
| Time from "resolved" to a posted customer update | The draft is ready when the call ends |
| Times the scribe spoke unasked | Should be zero; a scribe that talks over the commander gets muted |

**Next steps:** speaker labels from a conferencing platform's diarization instead of a picker, the action items pushed to the team's ticket tracker after the commander's yes, and the LLM brain measured on the fresh set.

All companies, people and systems here are fictional.
