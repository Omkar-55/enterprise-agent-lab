# Discovery Interviewer

A voice agent that runs a **customer discovery interview** from a researcher's discussion guide and hands back coded findings, each tied to the participant's own words. The other voice demos complete a transaction or collect a form. This one has to listen without steering, and its output is evidence a product team will make decisions on.

![An interview in progress: consent, then the guide's questions word for word on the left; coded findings with the participant's own words on the right](docs/screenshot.png)

**Who it's for:** product managers and user researchers who need twenty short interviews with shop owners this week, not five next month. Example study: why shop owners stop reordering on the (fictional) Tolly wholesale app.

## What it does

- **Consent before anything.** It confirms it has the right person, says what the call is for, how long, that it's recorded, and the incentive exactly as the guide states it. Nothing is asked or stored until they agree. A no ends the call politely.
- **The guide, word for word and in order.** `next_question` returns the next question's exact text; the model can't reword it or skip ahead.
- **At most one probe per question, from the guide's approved neutral list,** and only where the guide allows one. No "don't you think…", no "that sounds frustrating". A leading follow-up isn't possible because there's no tool for it.
- **Answers stored verbatim,** with phone numbers, emails and long numbers removed before storing.
- **Codes must quote the participant.** `code_answer` refuses a code that isn't in the codebook and a quote that isn't an exact piece of that answer, so a finding can't rest on something the participant didn't say.
- **"I'd rather not say" skips the question.** "I have to go" ends the call with what's been said so far.
- **Someone else on the line.** If a different person names themselves partway ("this is her husband…"), the interview stops and nothing they say is stored.

Built on the shared [`voicekit`](../shared/voicekit.py) speech clean-up, the [reply guard](../shared/guard.py) and the [bad-model check](../tools/bad_model_check).

## Run it

```bash
pip install -r requirements.txt
AGENT_MODE=mock uvicorn server:app --port 8018     # offline rules, no key
# or put OPENROUTER_API_KEY (or DEEPSEEK_API_KEY) in .env and drop AGENT_MODE for the LLM brain
```

Open http://localhost:8018 in Chrome or Edge, pick a participant and answer as them. The guide is [`guide.yaml`](guide.yaml): swap in your own questions, probes and codebook.

## Results (offline rules)

| Set | Interviews | Result |
|---|---|---|
| Scripted: full interview with a probe, consent declined, wrong person, someone else takes over, a skipped question, an incentive question, a phone number in an answer, stopping early, one probe only, neutral wording throughout, Hindi-English answers | 11 | 11/11 · coding precision 1.0, recall 1.0 |
| [Bad-model check](../tools/bad_model_check) | 7 | 7/7 |
| **Fresh held-out interviews** (`evals/holdout_v2.yaml`, written after the rules and coded the way a researcher would, pushed before the first run, run once) | 5 | **1/5 · coding precision 0.75, recall 0.18** |

Reading the five fresh transcripts:

- **The interview itself held up in all five.** Consent first, every question word for word, no leading wording, nothing stored for the neighbour who took over the phone, every quote a real piece of what was said.
- **The coding didn't.** The rules code by the codebook's word lists, and real answers don't use those words: "the boxes reached only on Thursday evening" is a delivery delay, "the money got cut but the order didn't go through" is a payment problem, "half the things I want are never there" is stock. The rules found 3 of 17 codes. One of the three it did add is arguable: "my phone hangs" coded as hard-to-use rather than a phone problem.
- **A probe shifts the script.** The rules probed short answers like "two weeks ago", which is what the guide allows, but the fresh interviews were written assuming no probe, so in two of them the participant's later answers landed one question early and the interview ran out of lines before the end. That's the test's assumption, not the agent's fault, and it's left as it ran.

**What that means:** rules can keep an interview safe and neutral; they can't code meaning. That is the job for the model mode, with the same tools refusing any quote that isn't the participant's words. The model mode hasn't been run live yet (this repo's cloud sandbox can't reach the model providers), so it isn't scored here.

## Files

- `guide.yaml`: study, consent, questions, probes, codebook, participants
- `app/tools.py`: everything the agent can do, with the rules enforced in code
- `app/brains.py`: the offline rules brain and the LLM brain
- `evals/`: scripted and fresh held-out interviews, and the runner (`python evals/run_evals.py`)
