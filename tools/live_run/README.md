# Live run: every theme's evals against a real model, one key, one report

Every demo in this repo runs offline, and every eval has so far been run with rules or simulated models only, because the
cloud workspace that built them can't reach a model provider. This runner closes that gap on your laptop: one key, one
command, a cost estimate before anything is spent, a hard spending cap, and one report that puts rules and model side by side.

```bash
cp tools/live_run/.env.example tools/live_run/.env     # put OPENROUTER_API_KEY (or DEEPSEEK_API_KEY) in it
python tools/live_run/live_run.py --estimate           # the plan and the cost range; makes no model calls
python tools/live_run/live_run.py --cap 13             # runs it, asks before starting, stops before going past $13
python tools/live_run/live_run.py --resume latest      # carries on after a failure or a stop at the cap
```

Install each theme's requirements first (each folder's README says how). A theme whose packages aren't installed is
skipped and listed as such in the report; the rest still run.

## What it runs

It reads what to run from each theme's own eval lists and calls each theme's own commands; nothing is copied.

| Theme | Rules | Model | Read from |
|---|---|---|---|
| Voice | `tools/run_all_evals.py --mode mock --only <demo>` | `--mode llm --only <demo>` | the `DEMOS` table in `voice_agents/tools/run_all_evals.py` |
| Generative UI | `<demo>/eval_*.py` | `<demo>/eval_*.py --model` | the `run` lines in `generative_ui_agents/run_evals.sh` |
| Agent skills | `harness/skill_eval.py` and `harness/trigger_eval.py --provider mock` | `--provider openrouter` (or `deepseek`) | `agent_skills/harness` |
| Computer use | `python -m <demo>.fault_eval` | `... --planner openrouter` | the three featured demos (`--all-demos` for all nine) |
| Image and video | not covered | not covered | see below |

Before the evals, it makes one tiny **smoke call** per theme with that theme's model (an image call for the two vision
themes), so a wrong key or a model that can't see images is found for a fraction of a cent, not halfway through.

**Not covered: image and video.** Their scenario evals simulate the vision model's readings from what the generator drew,
so they measure the forensics and routing code, not the model, and there is no model mode to compare. The smoke call still
checks that the vision model answers.

**Also not in the model column:** evals whose logic is plain code have no model path (the generative UI guardrail,
incident and fraud scorecard evals, and the Hindi-English language layer in voice); the report shows their rules
result and "no model mode".

## Cost

The estimate is printed before anything runs, per theme and in total, and the runner asks before starting (or pass `--yes`). It counts the scenarios as they are on the day, so it grows as demos are added; the table below is from Dec 29, 2026.

| Theme | Model calls | How the calls are counted | Tokens per call (in / out) | Cost at DeepSeek Flash prices |
|---|---|---|---|---|
| Voice | 2,137 to 4,279 | about 1,425 caller turns in the scenario files (30 assumed for each of the two demos that replay transcripts), 1.5 to 3 model calls per turn (tool calls, then the reply) | 3,000 / 150 | $2.31 to $4.62 |
| Generative UI | 171 to 685 | eval cases in the model-mode evals, from half of them (some cases are code-only) to two calls each | 900 / 150 | $0.08 to $0.31 |
| Agent skills | 259 to 608 | 30 skill-eval cases at 5 to 13 calls (baseline, then the tool loop), plus 109 triggering requests at 1 to 2 | 4,000 / 500 and 3,500 / 40 | $0.39 to $0.94 |
| Computer use | 1,241 to 3,721 | 31 injected-failure scenarios across the three featured demos, 40 to 120 browser steps each | 5,000 / 200 | $2.16 to $6.47 |
| Image and video | 1 | smoke call only | small | under $0.01 |
| **All** | | | | **$4.93 to $12.34** |

Prices: $0.30 per 1M input tokens on a cache miss and $1.20 per 1M output (DeepSeek's price list, Dec 2026, as the image
and video READMEs quote it). With an OpenRouter key the runner reads the model's live price from OpenRouter instead.
Prompt caching and DeepSeek's off-peak discount would lower the real figure. Without computer use
(`--themes voice generative_ui skills image_video`) the range is $2.77 to $5.87.

A calibration point: against the stand-in below, the real generative UI and skills prompts came to $0.30 at these prices,
inside the estimate for those two themes ($0.47 to $1.25), on the low side because the stand-in's empty answers end the
skills' tool loops early.

## The spending cap

`--cap` (default $3) is a hard stop. Between steps the runner reads what the key has actually spent from the provider
(OpenRouter's key endpoint, or DeepSeek's balance), and it doesn't start a step whose high estimate would take the total
past the cap. If the provider doesn't report spend, it counts the high estimate of every step that ran instead. A step
that has started finishes, so set the cap with the largest step in mind (a computer use demo, about $2 at the high end).
For a second safety net, set a credit limit on the key itself in your OpenRouter settings.

## Failures and resuming

Each step's outcome is saved to `runs/<id>/state.json` as it finishes. A step that fails, times out or hits the cap is
recorded and the run moves on (or stops, at the cap); `--resume latest` reruns only what didn't finish. A refused key stops
the run at the first smoke call. Rate limits, server errors and timeouts on the runner's own calls are retried with
backoff (honouring `Retry-After`); inside each theme, its own client does the retrying.

## The key

It is read from `tools/live_run/.env` (ignored by git) and passed only into the environment of each theme's model-mode
command. The runner never prints it or writes it anywhere: logs, the state file and the report are scrubbed of it, even if
a theme's own output were to print it (a test checks exactly that). Rules-mode commands get no key at all.

## The report

`runs/<id>/report.md`: what was spent and where the number came from, the smoke calls, then one row per eval with the
rules result and the model result side by side, the themes not covered and why, and the estimate it started from. Each
step's full output is in `runs/<id>/logs/`. Each theme's own result files are also written where that theme normally
writes them (for example `voice_agents/tools/results/` and `computer_use_agents/<demo>/docs/fault_report_model.md`).

## Tests

```bash
python -m pytest -q tools/live_run/tests                              # 6 tests, a few seconds, no key, no network
LIVE_RUN_INTEGRATION=1 python -m pytest -q tools/live_run/tests -k real   # the real generative UI and skills evals against the stand-in
python tools/live_run/standin.py --port 8790                          # the stand-in on its own
```

`standin.py` is a local OpenAI-compatible server that answers like a provider, reports spend on `/key` and a price on
`/models`, and can be told to misbehave. The tests run the runner against it with a small fake repo of the same layout:
a smoke call rate limited twice (retried, then answers), a theme command that prints the key (scrubbed everywhere), one
that hangs (timed out, marked failed), one that fails once (passes on `--resume`), a smoke call that times out four
times and one that returns a non-JSON body or JSON without an answer (that theme's model steps are skipped, the others
run), a refused key (the run stops after one call), and a cap smaller than the first step (nothing runs). The integration
test runs the real generative UI and skills evals against it end to end.

**Not tested:** against a real provider, since this workspace can't reach one; the voice and computer use model steps
against the stand-in (voice needs packages not installed here, and computer use always calls the provider's own
address); and the provider spend endpoints, which the runner reads as documented but hasn't seen answer.
