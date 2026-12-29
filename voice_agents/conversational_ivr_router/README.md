# ☎️ Conversational IVR Router

"Press 1 for billing, press 2 for…" replaced by "In a few words, what are you calling about?". The router classifies what the caller says, asks a short either/or question when it isn't sure, finishes simple jobs itself (outage check, router reboot), sends safety reports straight to an emergency team, and gives every human agent a handoff with everything the caller already said.

![A slow-internet call: intent scores, a router reboot that didn't help, and the handoff the human agent sees](docs/screenshot.png)

Built for a fictional broadband and mobile provider, LinkWave. Runs offline with a tiny naive Bayes classifier trained only on the examples in `taxonomy.yaml`, or with an LLM classifier through OpenRouter or DeepSeek.

## Who it's for

| | |
|---|---|
| **Users** | Anyone calling a telecom, utility, bank or insurer's main number |
| **Buyer** | Head of contact centre / customer experience |
| **Job to be done** | Get callers to the right team (or solve it) on the first try, without menu trees |
| **Why it matters** | Misroutes cost a transfer, a repeat explanation and often a repeat call; menu trees push callers to "press 0" for everything |

## The routing policy

| Situation | What the caller gets |
|---|---|
| Top intent ≥ 0.55 confidence | Routed to that team, or self-service if the intent has one |
| Below 0.55 | "Is it about a question about your bill, or a payment problem?" (top two guesses) |
| Still unclear after 2 questions | A person, with the transcript ("zero out", never a dead end) |
| Safety hazard (≥ 0.30) | "If anyone is in danger, call 112" and straight to the emergency field team |
| "Agent!" | One chance to say what it's about so the right team picks up; then a person either way |
| No internet | Outage check by PIN code; a known outage ends the call with an SMS promise (contained) |
| Slow internet | Guided router reboot; if it doesn't help, routed with "reboot tried" in the handoff |

Every decision is logged with the top three intents and their scores, and the UI shows them as bars per turn.

## Quick start

```bash
cd voice_agents/conversational_ivr_router
pip install -r requirements.txt

uvicorn server:app --port 8003        # open http://localhost:8003 in Chrome or Edge
python cli.py                         # terminal version
python evals/run_evals.py             # classifier metrics + call flows
pytest -q                             # 16 tests
```

For the LLM classifier: `cp .env.example .env`, set `OPENROUTER_API_KEY` or `DEEPSEEK_API_KEY`, then `python evals/run_evals.py --classifier llm`. **The LLM classifier has not been run on a live model yet**; its parsing and guard against invented intents are tested with a fake client.

## Evals

**Intent classification**, 49 held-out utterances written separately from the training examples (including Hinglish, speech-to-text noise and out-of-scope requests). Offline naive Bayes, at 0.12 ms per utterance:

| Metric | Value |
|---|---|
| Top-1 accuracy | 96% |
| Routed directly (confidence ≥ 0.55) | 76% |
| Routed to the wrong team | 2.0% |
| Would ask a clarifying question | 24% |

The threshold came from a sweep, which the eval prints every run:

| Threshold | Routed directly | Routed wrong |
|---|---|---|
| 0.30 | 92% | 2.0% |
| 0.55 | 76% | 2.0% |
| 0.80 | 55% | 2.0% |

The one confident miss is instructive: "I'm getting only 20 Mbps on a 200 Mbps plan" goes to plan upgrades, because the word "plan" dominates. That's the kind of case an LLM classifier should fix, and the eval will show whether it does.

**Call flows**, 10 scripted calls covering outage self-service, reboot success and failure, a safety report, agent requests with and without a reason, a vague caller who zeroes out, cancellation and relocation: 10/10 pass offline.

**Harder calls**, 9 more flows:

| Group | Calls | Offline |
|---|---|---|
| Interruptions | switching to "just cancel" halfway through the reboot steps, asking for a person during them, "wait, let me check" before the PIN code | 3/3 |
| Mishearing | "five six double zero six six", "my in ternet is not wrking at al", "my bil is to high this munth" | 3/3 |
| Angry callers | "fifth time I'm calling... connect me now" (straight to tech support, marked as a repeat call), swearing about the router, "I'm switching to another provider" | 3/3 |

The first run passed 3 of 9. Self-service trapped callers who asked for a person or changed their mind, "double zero" wasn't read, garbled words lowered the classifier's confidence, and a repeat caller was asked what it was about like anyone else. The router now cleans speech-to-text damage before classifying (joins split words, corrects near-miss spellings against the taxonomy's own words, drops swearing), lets callers out of self-service, and sends repeat callers straight to the team for their issue. Two training phrases were added for "keeps dropping"; the 49 held-out utterances were not touched and accuracy on them is unchanged at 96%.

## PM notes

| Metric | Why |
|---|---|
| First-time-right routing | The headline; measured as calls not transferred again within the first minute |
| Containment (self-service resolved) | Outage and reboot calls that never needed a person |
| Clarify rate and average turns to route | The cost of caution; the threshold trades this against misroutes |
| Zero-out rate | Callers we failed; review these transcripts weekly to grow the taxonomy |
| Repeat calls within 48 h | Catches "contained" calls that weren't really solved |

**Tradeoffs designed in**

- *Threshold*: lower routes more callers directly but sends more to the wrong team. Misroutes cost more than one clarifying question, so the default leans cautious; the sweep makes the trade visible to ops.
- *Agent requests*: honouring "agent" instantly is kinder; asking why once gets them to the right team. The router asks once, then connects either way.
- *Urgent safety*: a lower bar on purpose. A false alarm costs the field team a call; a miss could cost much more.
- *Self-service*: only for jobs that are safe and verifiable (outage status, reboot). Billing changes and cancellations always reach a person.

**Rollout**: shadow the existing menu (log what the router would have done) → A/B 10% of calls → expand intent by intent. Retrain the taxonomy monthly from zero-out transcripts.

## Files

```
taxonomy.yaml          intents, queues, self-service and urgent flags, training examples, threshold
app/classifier.py      naive Bayes (offline) and LLM classifier, same interface
app/router.py          routing policy, clarifying questions, self-service flows, handoff
server.py, static/     FastAPI app and the call page with live intent bars
cli.py                 terminal version
evals/                 held-out utterances, call flows, runner with threshold sweep
tests/                 policy tests with a stub classifier, LLM parsing, HTTP, eval floors
```
