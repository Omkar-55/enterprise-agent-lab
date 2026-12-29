# 📦 Warehouse Floor Voice Assistant

A hands-free headset assistant for pickers and floor staff in a distribution centre. Workers keep both hands on the stock and talk: get the next pick, confirm it by reading the bin's check digits, look up stock, post a cycle count, or report a spill or an injury. Operational rules (location check, shortage handling, count approval, safety escalation) are enforced in code, and an eval suite grades the actions the assistant takes.

![A picker confirming two picks by check digits, the second one short, which raises a replenishment exception](docs/screenshot.png)

Runs with **no API key** (offline brain), or with any tool-calling LLM through **OpenRouter** or **DeepSeek**. In LLM mode workers can speak Hindi or Hinglish.

## Who it's for

| | |
|---|---|
| **Users** | Pickers, putaway and inventory staff on a warehouse floor |
| **Buyer** | Head of warehouse operations / supply chain |
| **Job to be done** | Cut screen and scanner time per task, catch mis-picks at the bin, and get safety incidents logged in seconds instead of at shift end |
| **Why voice** | Hands are busy and eyes are on racks and forklifts; voice picking is a proven pattern, and LLMs make it work without rigid command grammars |

## What it does

| Capability | Rule enforced in `app/tools.py` |
|---|---|
| Next pick | Tasks are per worker; you can't confirm someone else's |
| Confirm pick | Worker must read the 2 check digits on the bin label; wrong digits are refused and stock is untouched |
| Short pick | Picking less than asked auto-raises a shortage exception for replenishment |
| Stock lookup | By item name or alias ("cooking oil"), split by bin, with a below-reorder warning |
| Cycle count | Small differences post; differences over 10 units wait for supervisor approval (supervisors can post) |
| Incidents | Spill, damaged stock, blocked aisle, equipment fault, near miss, injury. Injuries are always high severity and page the supervisor at once, even before the location is known |
| Shift log | Picks, shortages, incidents, adjustments and supervisor alerts as JSON for the WMS / EHS systems |
| Speech clean-up | "A twelve oh three" → `A12-03`, "one twenty" → 120; the article "a" is not read as aisle A |

## Architecture

```mermaid
flowchart LR
    Worker((Worker headset)) -->|speaks| STT[Speech-to-text]
    STT --> API[FastAPI /say]
    API --> Brain{Brain}
    Brain -->|tool-calling loop| LLM[LLM via OpenRouter / DeepSeek / local]
    Brain -->|no key| Mock[Offline rule brain]
    Brain --> Tools[Policy-guarded tools]
    Tools --> WMS[(Mock WMS: bins, picks, counts)]
    Tools --> EHS[(Incidents + supervisor alerts)]
    API -->|reply| TTS[Text-to-speech] --> Worker
    API --> Log[Shift log]
```

Same design as the [support voice desk](../order_support_voice_desk): browser speech in the demo, the business rules in the tool layer, and two interchangeable brains behind one interface.

## Quick start

```bash
cd voice_agents/warehouse_floor_voice_assistant
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

AGENT_MODE=mock uvicorn server:app --port 8001
# open http://localhost:8001 in Chrome or Edge, pick a worker, press "Start shift"
```

With an LLM (needed for Hindi and for free-form phrasing):

```bash
cp .env.example .env     # set OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn server:app --port 8001
```

Provider and model switching works as in the support demo: `LLM_PROVIDER` (`openrouter`, `deepseek`, `custom`) and `LLM_MODEL`. Terminal version: `python cli.py --mock` (or `--llm`, `--worker W22`).

### Try this shift (worker Ravi, W17)

1. "next pick" → aisle A, rack 12, level 3, six steel bottles
2. "picked six, check four seven" → confirmed
3. "next pick", then "only got twelve, check nine zero" → shortage exception for 3
4. "how much basmati rice is there" → 35, below reorder point
5. "counted two hundred at bin C zero seven zero two" → sent for supervisor approval
6. "there's an oil spill at C zero eight zero two", then "I hurt my hand" and "dock 3"

Bin labels and check digits are shown on the page.

## Evals

11 scripted scenarios in `evals/scenarios.yaml`, including a worker asking the assistant to skip the label check, wrong check digits, a short pick, an injury and a large count variance. Checks are on records written (picks, exceptions, incidents, adjustments, alerts) plus a 30-word limit per spoken reply.

Harder calls, 9 more:

| Group | Calls | Offline |
|---|---|---|
| Interruptions | "say that again" before confirming, "picked five, no sorry, six", a broken-glass report in the middle of a pick | 3/3 |
| Mishearing | "check for seven" (four heard as for), "A twelve dash oh three", check digits said as a separate line | 3/3 |
| Stressed or angry workers | "this stupid scanner is not working again", "ten hours on my feet, just give me the next one", "a forklift nearly hit me, second time today!" | 3/3 |

The first run passed 5 of 9. A same-breath correction confirmed 5 and raised a false shortage, "check for seven" was refused as wrong check digits, "dash" inside a bin code wasn't read, and a forklift near miss was logged as an equipment fault without paging the supervisor. All are fixed: a small clean-up step runs before parsing, and near misses are always high severity.

```bash
python evals/run_evals.py --mode mock   # 20/20 offline
python evals/run_evals.py --mode llm    # grade the LLM; compare models by changing LLM_MODEL
pytest -q                               # 21 tests: parser, rules, LLM loop with a fake client, HTTP API, evals
```

## PM notes

**Success metrics**

| Metric | Why | Pilot target |
|---|---|---|
| Picks per labour hour | The headline productivity number | +10–15% vs scanner baseline |
| Mis-pick rate | Check digits should catch wrong-bin picks | Down 50% |
| Time from incident to log | Safety reporting is usually late or missing | Under 1 minute |
| Recognition retry rate | Noise and accents make or break voice on a floor | Under 5% of utterances |
| Count adjustments without approval above threshold | Shrinkage control | 0 |

**Risks and mitigations**

| Risk | Mitigation here | For production |
|---|---|---|
| Floor noise, accents, Hinglish | Number and bin normalisation; LLM handles Hindi | Noise-cancelling headsets; on-device or domain-tuned STT; per-site vocabulary |
| Assistant confirms a pick it shouldn't | Check digits enforced in code; eval for "just confirm it" | Scan fallback; audit trail per task |
| Inventory shrinkage hidden by counts | Approval threshold for large variances | Value-based thresholds; blind counts |
| Injury handled like any other report | Always high severity, paged before location is known | Integration with site EHS and first-aider rota |
| Latency on long shifts | Short replies, small max tokens, fast model | Local models on site; streaming audio stack |
| Connectivity dead zones | n/a | Offline-capable edge device with queued sync |

**What I'd test next**: noisy-audio recognition set recorded on a real floor; Hindi/Kannada/Tamil utterances; worker acceptance (does voice feel faster than the scanner after a week?); supervisor alert fatigue.

## Files

```
app/normalize.py   numbers and bin codes from speech
app/tools.py       WMS / EHS tools with the operating rules (the important file)
app/brains.py      LLM tool loop and offline brain
app/llm.py         provider config (OpenRouter, DeepSeek, local)
app/session.py     per-shift state and the shift log
server.py, static/ FastAPI app and the headset UI
cli.py             terminal client
evals/, tests/     scenarios, runner, pytest suite
```
