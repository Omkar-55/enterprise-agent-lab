# Live run: every theme's evals against a real model, one key, one report

Every demo in this repo runs offline, and every eval has so far been run with rules or simulated models only, because the
cloud workspace that built them can't reach a model provider. This runner closes that gap on your laptop: one key, one
command, a cost estimate before anything is spent, a hard spending cap, and one report that puts rules and model side by side.

## First time? Start with the check

Open a terminal in the `enterprise-agent-lab` folder and type:

```bash
python tools/live_run/live_run.py --check
```

(On a Mac, type `python3` if `python` isn't found; on Windows, `py`.) It looks at your Python version, the packages
each theme needs and your key, and prints what's missing with the exact lines to type, in order. It installs nothing,
changes nothing and makes no model call; to check the key it asks the provider's free account page whether the key is
accepted. Run it again after each fix until it says everything is there. A real run does the same check first and stops
with the same advice if the key or Python is missing.

What it can tell you:

| It says | What it means |
|---|---|
| Python 3.10 (or older) | The demos need 3.11 or newer; it says where to get it and how to run the check with the new one |
| N packages missing | It names them and which themes can't run without them, and gives one `pip install -r tools/live_run/requirements.txt` line (plus `requirements-computer-use.txt` and the Playwright browser download with `--with-computer-use`) |
| This Python won't install packages for everyone | Common with Homebrew Python on a Mac: it gives the two lines to make a separate `.venv` folder first |
| No key yet | It gives the copy command for `.env.example` and where to paste the key |
| The key doesn't look right, or the provider refused it | It says where to copy it again |
| Not checked | It couldn't reach the provider (no internet or a firewall); the real run tries again |

The key is never printed: the check only says which provider's key it found.

## Running it

```bash
cp tools/live_run/.env.example tools/live_run/.env     # put OPENROUTER_API_KEY (or DEEPSEEK_API_KEY) in it
python tools/live_run/live_run.py --estimate           # the plan and the cost range; makes no model calls
python tools/live_run/live_run.py                      # all five themes; asks first; stops before $9
python tools/live_run/live_run.py --with-computer-use --cap 12   # the full computer use set instead of its nine-run sample
python tools/live_run/live_run.py --resume latest      # carries on after a failure or a stop at the cap
```

`python -m pip install -r tools/live_run/requirements.txt` installs what four of the five themes need, in one go; computer use also needs `requirements-computer-use.txt` and Playwright's browser (the check
says so if anything is missing). A theme whose packages aren't installed is skipped and listed as such in the report;
the rest still run.

## What it runs

It reads what to run from each theme's own eval lists and calls each theme's own commands; nothing is copied.

| Theme | Rules | Model | Read from |
|---|---|---|---|
| Voice | 2,608 to 5,224 | about 1,650 caller turns in the scenario files of the demos with a model mode (30 assumed where a demo replays transcripts), 1.5 to 3 model calls per turn (tool calls, then the reply) | 3,000 / 150 | $2.82 to $5.64 |
| Generative UI | `<demo>/eval_*.py` | `<demo>/eval_*.py --model` | the `run` lines in `generative_ui_agents/run_evals.sh` |
| Agent skills | `harness/skill_eval.py` and `harness/trigger_eval.py --provider mock` | `--provider openrouter` (or `deepseek`) | `agent_skills/harness` |
| Computer use | (the sample has no rules run; its table shows the scripted planner's result for the same scenarios) | `python -m cua_kit.first_model_run --planner openrouter`: nine runs across the three featured demos, each capped at 30 model steps | `SAMPLE` and `CALLS_PER_RUN` in `computer_use_agents/cua_kit/first_model_run.py` |
| Computer use, full (with `--with-computer-use`) | `python -m <demo>.fault_eval` | `... --planner openrouter` | the three featured demos (`--all-demos` for all) |
| Image and video | `evals/run_evals.py` | `evals/run_evals.py --model` | every demo whose scenario eval takes `--model` (all 17) |

Before the evals, it makes one tiny **smoke call** per theme with that theme's model (an image call for the two vision
themes), so a wrong key or a model that can't see images is found for a fraction of a cent, not halfway through.

**Image and video** joined the default run on Dec 29, once all 17 demos' scenario evals took `--model`. The runner picks
up any `evals/run_evals.py` that accepts `--model`, passes the key and `LLM_PROVIDER` in its environment, reads its
`N/M scenarios pass` lines, and takes the number of calls from `EVAL_MODEL_CALLS = (low, high)` in that file (30 to 90 if
it's missing). Images are counted from `EVAL_MODEL_IMAGES = n` where a demo gives it, otherwise one per call, at an
assumed 1,100 input tokens each. At the default sample it's about 150 to 190 calls and under $0.20, so it's in the
default run rather than behind a flag.

**Also not in the model column:** evals whose logic is plain code have no model path (the generative UI guardrail,
incident and fraud scorecard evals, and the Hindi-English language layer in voice); the report shows their rules
result and "no model mode".

## Cost

The estimate is printed before anything runs, per theme and in total, and the runner asks before starting (or pass `--yes`). `--estimate` works before any key is added: it prices the plan at the listed DeepSeek Flash price, with no network call. It counts the scenarios as they are on the day, so it grows as demos are added; the table below is from Dec 29, 2026.

| Theme | Model calls | How the calls are counted | Tokens per call (in / out) | Cost at DeepSeek Flash prices |
|---|---|---|---|---|
| Voice | 2,468 to 4,944 | about 1,560 caller turns in the scenario files of the 20 demos with a model mode (30 assumed where a demo replays transcripts), 1.5 to 3 model calls per turn (tool calls, then the reply) | 3,000 / 150 | $2.67 to $5.34 |
| Generative UI | 182 to 732 | eval cases in the model-mode evals, from half of them (some cases are code-only) to two calls each | 900 / 150 | $0.08 to $0.33 |
| Agent skills | 259 to 608 | 30 skill-eval cases at 5 to 13 calls (baseline, then the tool loop), plus 109 triggering requests at 1 to 2 | 4,000 / 500 and 3,500 / 40 | $0.39 to $0.94 |
| Computer use (default) | 450 to 1,080 | the nine-run sample: 50 to 120 calls a run, each run capped at 30 model steps | 3,100 / 200 | $0.53 to $1.26 |
| Computer use, full (`--with-computer-use`) | 1,240 to 3,720 | 31 injected-failure scenarios across the three featured demos, 40 to 120 browser steps each | 3,130 / 200 | $1.46 to $4.39 |
| Image and video | 152 to 192 | each of the 17 demos' own `EVAL_MODEL_CALLS` at its default sample (2 to 40 calls), one image a call unless the demo says more | 800 plus 1,100 a picture / 300 | $0.14 to $0.18 |
| **Default run (all five themes)** | | | | **$3.96 to $8.35** |
| **With the full computer use set** | | | | **$4.89 to $11.48** |

Prices: $0.30 per 1M input tokens on a cache miss and $1.20 per 1M output (DeepSeek's price list, Dec 2026, as the image
and video READMEs quote it). With an OpenRouter key the runner reads the model's live price from OpenRouter instead.
Prompt caching and DeepSeek's off-peak discount would lower the real figure.

A floor to check the estimate against: the stand-in below bills the real prompts, tool definitions included, at the same
prices. The default run came to $0.77 there (voice $0.47, generative UI $0.03, skills $0.27), before image, video and computer use joined it. That is one model call per
turn with empty answers, so no tool results and no history growth; a real model makes more and longer calls, which is
what the estimate's range allows for.

## The spending cap

`--cap` (default $9, just above the default run's high estimate of $8.35) is a hard stop. Between steps the runner reads what the key has actually spent from the provider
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

`runs/<id>/report.md`, written for someone who doesn't read code. **[Here is a sample](sample_report_standin.md)**, made
against the stand-in and labelled as not real at the top: its model columns mean nothing, its rules columns are real.

- **At a glance:** per theme, how many cases the rules got right, how many the model got right (on the same cases), how
  many were wrong with nobody asked (where the eval measures it), and what the model cost.
- **One table per theme:** a row per demo with what it tests in plain words, rules versus model, wrong with nobody asked
  (rules → model), and the model's cost and time per case. Skipped or failed steps are explained under the table.
- **Not covered yet**, the **estimate** the run started from, and the raw summary lines in a collapsed section.

`--report-only latest` rewrites a report from the saved results without any calls. Each step's full output is in
`runs/<id>/logs/`. Each theme's own result files are also written where that theme normally
writes them (for example `voice_agents/tools/results/` and `computer_use_agents/<demo>/docs/fault_report_model.md`).

## Tests

```bash
python -m pytest -q tools/live_run/tests                              # 21 tests, under a minute, no key, no network
LIVE_RUN_INTEGRATION=1 python -m pytest -q tools/live_run/tests -k real   # the real generative UI and skills evals against the stand-in
python tools/live_run/standin.py --port 8790                          # the stand-in on its own
```

`standin.py` is a local OpenAI-compatible server that answers like a provider, reports spend on `/key` and a price on
`/models`, and can be told to misbehave. The tests run the runner against it with a small fake repo of the same layout:
a smoke call rate limited twice (retried, then answers), a theme command that prints the key (scrubbed everywhere), one
that hangs (timed out, marked failed), one that fails once (passes on `--resume`), a smoke call that times out four
times and one that returns a non-JSON body or JSON without an answer (that theme's model steps are skipped, the others
run), a refused key (the run stops after one call), a cap smaller than the first step (nothing runs), the default themes,
the report's numbers for each theme's output format, and an image demo joining once its eval takes `--model`. The
integration test runs the real generative UI and skills evals against it end to end.

`tests/test_first_run_check.py` covers the first-run check: a fresh laptop with nothing installed and no key gets every
step in order; a full setup is called ready and the key never appears; a refused, malformed or empty key; no network
(counted as not checked, not as a problem); Python 3.9 (stops before any package advice); a Python that refuses pip
installs (a virtual environment first); computer use's extra packages; running from another folder; the runner and the
check still parse on Python 3.8, so an old Python gets the plain message and not a syntax error; and the requirements
file covering every module the default themes need; and `--estimate` working before any key is added, with no network call.

The sample report is a full default run against the stand-in: all 17 voice demos' model mode, 9 generative UI model
evals and both skills evals finished, each called through its own command.

**Not tested:** the first-run check on Windows and on a real Mac (its Windows commands and the Homebrew case are
checked only by the tests above), and the key check against a real provider's account page. Also not tested: the run against a real provider, since this workspace can't reach one; computer use against the stand-in (its
model client now takes `LLM_BASE_URL`, so the same test works where its packages are installed, but `anthropic` isn't
installed here); and the provider spend endpoints, which the runner reads as documented but hasn't seen answer.
