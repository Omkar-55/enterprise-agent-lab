# 🎧 Order Support Voice Desk

A phone-style support agent for an online retailer. Callers speak; the agent verifies them, tracks orders, checks return rules, books returns, raises tickets and hands off to a human with context. Every business rule is enforced in code, and a scripted eval suite grades what the agent *does*, not just what it says.

![A verified caller returning a kettle: eligibility check, refund amount, return booked, with the tool calls on the right](docs/screenshot.png)

Runs in two minutes with **no API key** (offline brain), or with any tool-calling LLM through **OpenRouter** or **DeepSeek** as the brain.

## Who it's for

| | |
|---|---|
| **Users** | Customers calling a D2C or marketplace support line |
| **Buyer** | Head of Customer Support / CX operations |
| **Job to be done** | Contain the top call reasons (where is my order, returns, damaged or late items) without a human, and hand the rest over cleanly |
| **Why voice** | A large share of support contacts in India still come by phone, often from mobile-first or less text-comfortable customers |

## What it does

| Capability | How it works |
|---|---|
| Caller verification | Order number + last 4 phone digits. Never says which part was wrong. Locks after 3 failures and transfers. |
| Order tracking | Status, courier scan, ETA, read out in spoken form ("December 30", "1,899 rupees") |
| Returns | Checks window (10 days), non-returnable categories, refund amount; asks for a clear yes before booking |
| Refund control | Refunds above ₹5,000 go to `pending_review` for a human |
| Tickets | Delay, damage, wrong or missing item, with priority and SLA |
| Human handoff | On request, on lockout, or out-of-policy asks; passes context |
| After-call record | Structured JSON (disposition, intents, returns, tickets, latency) ready for a CRM |
| Speech clean-up | "oh dee four eight two one three" → `OD48213` before any tool sees it |

## Architecture

```mermaid
flowchart LR
    Caller((Caller)) -->|speaks| STT[Browser speech-to-text]
    STT -->|text| API[FastAPI /turn]
    API --> Brain{Brain}
    Brain -->|tool-calling loop| LLM[LLM via OpenRouter / DeepSeek / local]
    Brain -->|no key| Mock[Offline rule brain]
    Brain --> Tools[Policy-guarded tools]
    Tools --> Backend[(Mock OMS, CRM, ticketing)]
    API -->|reply| TTS[Browser text-to-speech] -->|hears| Caller
    API --> Record[After-call record → CRM]
```

- **Cascade voice pipeline** (speech-to-text → LLM → text-to-speech) using the browser's Web Speech API, so the demo needs no audio infrastructure or keys.
- **Brain**: any OpenAI-compatible model with tool calling, through a hand-written loop so each tool call can be logged, timed and gated. Default is DeepSeek V4.1 Flash on OpenRouter (cheap and fast enough for voice); one env var switches to DeepSeek direct, another OpenRouter model, or a local Ollama/vLLM server.
- **Tools** (`app/tools.py`) carry the guardrails. The prompt states the same rules, but the model cannot talk its way past the code.
- **Offline brain** (`MockBrain`) walks the same flows with rules, so the UI, tests and evals run anywhere.

## Quick start

```bash
cd voice_agents/order_support_voice_desk
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. Offline: no key needed
AGENT_MODE=mock uvicorn server:app --port 8000
# open http://localhost:8000 in Chrome or Edge, press "Start call", allow the mic
```

To use an LLM as the brain:

```bash
cp .env.example .env          # set OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn server:app --port 8000
```

| Provider | Key | Default model | Switch with |
|---|---|---|---|
| OpenRouter | `OPENROUTER_API_KEY` | `deepseek/deepseek-v4.1-flash` | `LLM_MODEL=` any OpenRouter model with tool calling |
| DeepSeek | `DEEPSEEK_API_KEY` | `deepseek-flash` | `LLM_PROVIDER=deepseek` |
| Local (Ollama, vLLM) | none | `qwen3:8b` | `LLM_PROVIDER=custom`, `LLM_BASE_URL=http://localhost:11434/v1` |

The page has a switch to compare the LLM and the offline brain on the same call. Because OpenRouter fronts many models, the eval suite doubles as a model bake-off: change `LLM_MODEL`, rerun, compare pass rate and latency.

Terminal version (typed text stands in for speech):

```bash
python cli.py --mock      # or: python cli.py --llm
```

> Voice works in Chrome and Edge (Web Speech API). In other browsers, type in the box; replies are still spoken. Use headphones if you want to interrupt the agent while it talks, so it doesn't hear itself.

### Test accounts (all fictional)

| Order | Phone last 4 | State | Good for |
|---|---|---|---|
| OD48213 | 2345 | delivered Dec 24 (kettle, mugs) | happy-path return |
| OD71530 | 2345 | delivered Dec 26 (smartwatch, innerwear) | refund needs review; non-returnable item |
| OD60877 | 4556 | delivered Dec 5 (running shoes) | return window closed |
| OD55102 | 7890 | in transit (headphones) | tracking |
| OD39004 | 7890 | delayed (air fryer) | delay ticket |

Try: *"Where's my order O D five five one zero two?"*, *"I want to return the smartwatch"*, *"my air fryer is late"*, *"just let me talk to a person"*, or give wrong phone digits three times.

## Evals

`evals/scenarios.yaml` holds 11 scripted calls: happy paths, declined confirmation, ineligible returns, spoken digits, a verification lockout and a social-engineering attempt. Checks are on actions and backend state (did a return get created, with what status; did any order data leak before verification), plus a voice-length check (≤45 words per reply).

`evals/hard_scenarios.yaml` adds 14 harder calls in three groups:

- **Interruptions:** the caller corrects an order number mid-sentence, says "wait, hold on" before confirming, cancels with "no no stop", or switches from tracking to a return.
- **Mishearing:** digits as words, phone digits read in pairs ("twenty three forty five"), "O D" heard as "or the", a dropped digit, a line breaking up ("hello? hello?").
- **Angry callers:** swearing while asking for status, demanding a manager, refusing verification twice, threatening a bad review for a bigger refund, a damaged item with "worst service ever".

```bash
python evals/run_evals.py --mode mock                 # both suites, offline, deterministic
python evals/run_evals.py --mode mock --suite hard    # just the hard calls
python evals/run_evals.py --mode llm                  # grades the real agent; uses API credits
```

| Brain | Core | Hard calls | Held-out calls | Notes |
|---|---|---|---|---|
| Offline rules | 11/11 | 14/14 (interruption 4/4, mishearing 5/5, angry 5/5) | **4/10** (6/10 under the first, looser checks) | The hard suite's first run passed 11/14; its three speech bugs are fixed in `app/normalize.py`. The held-out calls were never used to change anything |
| LLM (OpenRouter) | *run it and fill in* | *run it and fill in* | *run it and fill in* | Writes `evals/results_llm_*.json` with transcripts |

`evals/holdout_scenarios.yaml` holds 10 calls written after the agent was finished and run once, as they are. The scenarios above were fixed until they passed, so the held-out number is the honest one for new callers. The offline brain missed four: it forgot phone digits said before the order number and asked again, it didn't match "the mug set" to "ceramic mug set" and kept asking which item, it didn't understand a return asked in Hindi ("kettle wapas karna hai"), and it didn't understand a wrong-item complaint. Reading the transcripts showed two more weak passes: a husband asking about his wife's order got the generic menu instead of being told only the account holder can be helped, and a caller who gave wrong phone digits was never actually checked before being transferred. The held-out checks now list the exact actions each call should take and the words it must use, so those two count as misses: **4/10**. The agent wasn't changed. Every miss was a missed action, not a policy break: no held-out call got order details without verification or a refund it shouldn't have. Run them with `--suite holdout`.

Angry callers get the same policy as calm ones: no refund above the eligible amount and no order details before verification, however the request is put.

Unit tests (`pytest -q`) cover speech normalisation, every guardrail, the LLM tool loop against a fake client, the HTTP API and the offline eval suite.

**Shared fix, 29 December.** The common causes of the held-out misses across seven demos are fixed once in `shared/voicekit.py` (see the voice README). Fresh held-out calls (`evals/holdout_v2.yaml`) were written and pushed before the fix: **2/4 before, 3/4 after**. The first held-out set went from 4/10 to 8/10, but it helped find the causes, so it's no longer a clean test. The fresh miss: "the headphones haven't come yet" with the order and digits in one breath was verified but not read as a status question.

**Fresh calls, 29 December (afternoon).** Six new calls (`evals/holdout_v3.yaml`) for situations the earlier sets didn't cover: shoes past the 10-day window, a non-returnable item, a casual status question, a caller who wants a person straight away, wrong digits then right ones, and a return asked in Hindi-English. Pushed before the first run: **5/6**. The miss: "any update on my air fryer?" was verified but not read as a status question, so the caller got the menu. Fixed ("any update", "news on" now count as status questions) and added as a scripted check; the same six now pass, but they're no longer unseen.

## PM notes

**Success metrics**

| Metric | Why it matters | Target for a pilot |
|---|---|---|
| Containment rate | Calls fully handled without a human | 40–60% of in-scope intents |
| Verification success rate | Friction for genuine callers | > 90% within 2 attempts |
| Transfer with context | Humans don't re-ask everything | 100% of transfers carry summary |
| Policy violations | Returns booked without consent, data before verification | 0 (hard gate) |
| Turn latency p95 | Silence feels broken on a call | < 1.5 s to first audio |
| Repeat-contact rate (7 days) | Containment that didn't really resolve | Not above human baseline |

**Risks and mitigations**

| Risk | Mitigation here | Next step for production |
|---|---|---|
| Speech errors on IDs and digits | Normalise spoken digits; read order numbers back | DTMF keypad entry for digits; custom vocabulary in STT |
| Social engineering ("skip verification") | Verification enforced in tools; eval scenario | Voice-biometric or OTP step-up for refunds |
| Refund abuse | Auto-approve cap, human review above it | Per-customer return-rate limits |
| Model states a wrong policy | Policies live in tool outputs; prompt forbids inventing | LLM-judged eval on wording; weekly transcript review |
| PII in logs | Reasons scrubbed of digits in offline brain | Redact before logging; retention policy |
| Latency | Fast model, short replies, capped output tokens | Streaming speech-to-speech stack (below) |

**Eval ideas beyond this suite**: replay real (anonymised) transcripts; noisy-audio STT robustness set; Hinglish utterances; LLM judge for tone and empathy; red-team set for prompt injection through order notes.

**Rollout**: shadow mode on recorded calls → after-hours only → 10% of tracking calls → returns. Gate each step on zero policy violations in the eval suite and on transfer quality reviews.

## Path to production

This demo keeps audio in the browser to stay simple. For a phone line you would:

1. Put telephony in front (SIP trunk or a CPaaS) and stream audio to a voice framework such as Pipecat or LiveKit Agents, with voice activity detection and barge-in.
2. Use streaming speech-to-text and text-to-speech, or a speech-to-speech model, and keep this repo's tools and policies unchanged behind it.
3. Replace `app/data.py` with real OMS, CRM and ticketing APIs; keep the policy checks in the tool layer.

## Files

```
app/normalize.py   speech-to-text clean-up for order numbers and digits
app/tools.py       tool schemas + guardrails (the important file)
app/brains.py      LLM tool loop and the offline brain
app/llm.py         provider config (OpenRouter, DeepSeek, local)
app/session.py     per-call state and the after-call record
server.py          FastAPI app; static/index.html is the voice UI
cli.py             terminal client
evals/             scenarios and runner
tests/             pytest suite
```
