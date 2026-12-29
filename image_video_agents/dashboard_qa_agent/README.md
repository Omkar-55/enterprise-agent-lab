# 📊 Dashboard screenshot QA

Every Monday a BI team sends leadership a dashboard screenshot. The agent reads the screenshot, compares every headline number and every bar label with the **source data**, measures the bars **from the pixels**, and returns **SEND**, **FIX** (numbers right, chart misleading) or **BLOCK** (a number is wrong) with the reason, before anyone hits send.

![Six sample dashboards and what the agent decided](example_output/contact_sheet.png)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## The problem

Wrong numbers in a leadership report cost more trust than any other bug. The usual causes are dull: the refresh failed and last week's data went out, a region filter was left on, a percentage was formatted as a fraction, someone typed over a data label, or a bar chart's axis starts above zero and makes a 5% gap look like 50%. A BI analyst checks by eye on a Monday morning, under time pressure.

| Who | What they get |
|---|---|
| BI and analytics team | A pass/fail per dashboard before the send, with the exact number that's off and why |
| Report owners | A release note they can forward: what was checked and what was fixed |
| Leadership | Fewer corrections the day after |
| Data platform | Early warning when a refresh fails: the stale dashboard is caught, not read |

## How it works

```mermaid
flowchart LR
    S[Dashboard screenshot] --> V[DeepSeek Flash vision<br/>transcribe tiles, chart labels,<br/>axis range, period, refresh note]
    S --> P[Pixel check · free<br/>bar heights measured<br/>by series colour]
    D[Source data<br/>this period + last period] --> R
    V --> R{Rules in code}
    P --> R
    R -->|period stale, KPI off the source,<br/>category missing, bar height wrong| B[BLOCK]
    R -->|axis not at zero| F[FIX]
    R -->|all match| OK[SEND]
```

Design choices worth calling out:

- **The model transcribes; code compares.** The prompt asks for values exactly as shown, never rounded or fixed. All arithmetic (sums, the return-rate ratio, tolerances, rounding to the shown decimals) is in `dash_agent/qa.py`.
- **Two signals on the chart.** Bar heights are measured from the screenshot and fitted against the labels with a robust (median) scale, so a single typed-over label shows up even when the label itself matches the source.
- **It explains, not just flags.** If the KPIs match last period's source, the note says the refresh likely failed. If a KPI is off by 10x, it says number format. A missing category reads as "a filter left on?".
- **Misleading is not the same as wrong.** A truncated axis, or a right number in another unit (₹ 482 L next to a chart in crore), is FIX: the numbers are right, the picture isn't. Only wrong numbers BLOCK.
- **Root cause first.** A stale period or a missing region is listed before the KPI misses it explains.

## Run it

```bash
cd image_video_agents/dashboard_qa_agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1) No key needed: replays saved readings, scored against the correct routes
python -m dash_agent samples/dashboards.csv --screens samples/screens --mock --truth samples/ground_truth.json

# 2) Live: DeepSeek Flash by default (or --provider openrouter)
cp .env.example .env                      # add DEEPSEEK_API_KEY
python -m dash_agent samples/dashboards.csv --screens samples/screens --truth samples/ground_truth.json

# UI
streamlit run app.py

# Tests (offline)
pytest -q
```

Output in `outputs/dashboard_qa/`: `dashboard_qa.csv` (route and findings per screenshot), `release_note.md`, `contact_sheet.png`. See [`example_output/release_note.md`](example_output/release_note.md).

The company, regions and figures are **synthetic** (`scripts/make_sample_dashboards.py`). Which tiles map to which source columns, the tolerances and the series colour live in `rules/qa_rules.json`, one file per dashboard template.

### Sample run (mock mode)

```
DSH-01  SEND   Matches the source data
DSH-02  BLOCK  Shows period '8-14 Dec 2026', expected '15-21 Dec 2026'   (KPIs match last week: refresh failed)
DSH-03  FIX    Bar chart y axis starts at 0.8, not 0, so differences look bigger than they are
DSH-04  BLOCK  North bar is drawn 30% shorter than its label 1.32 (label may be typed over)
DSH-05  BLOCK  West missing from 'Revenue by region (₹ Cr)' (a filter left on?)
DSH-06  BLOCK  Return rate shows 0.6%, source says 6.1%; off by a power of ten, likely a number-format error
Eval: route accuracy 1.0, finding recall 1.0, no wrong numbers sent
```

## Scenario eval: harder screenshots

[`evals/run_evals.py`](evals/run_evals.py) generates 29 dashboards with new figures on every run and checks the route for each: clean screenshots scaled to 60% and 150% and saved as heavy JPEG, KPI drifts inside and outside tolerance, a typed-over label on each bar, axes cut at three heights, each region filtered out in turn, stale refreshes, format and unit bugs, and four model slips. The model's reading is simulated from what was drawn, so the eval measures the checks. It runs in CI and fails the build below 85%.

**Model mode.** `python evals/run_evals.py --model` sends a small sample, 4 dashboard screenshots (about 4 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

**Current result: 27/29 pass (93%).** One wrong screenshot would still be sent and one correct one is blocked:

- A bar drawn 5% short is under the 8% height tolerance. The tolerance is there so scaled and compressed screenshots don't trip it; a per-template tolerance or a crop at full resolution would close the gap.
- When the model misreads a correct label, the agent blocks. From one reading it can't tell a misread from a label someone typed over, so it fails safe. A second read of just that label is the next step.

The eval also found a real gap, now fixed: a revenue tile in lakh (₹ 429 L) with the chart in crore was blocked as wrong. Tiles are now converted between crore, lakh, million and thousand, and a correct number in a different unit is FIX, not BLOCK. Full table in [`evals/results.md`](evals/results.md).

![Some of the harder screenshots and what the agent said](evals/hard_cases.png)

```bash
python evals/run_evals.py     # prints every case and writes evals/results.md
```

## PM notes

### Success metrics

| Metric | Why it matters | Pilot target |
|---|---|---|
| Wrong numbers sent (should have blocked) | The one number that must stay near zero | 0 in the pilot quarter |
| Corrections issued after a send | What leadership actually notices | -80% vs the last two quarters |
| False blocks | Analysts stop trusting a noisy gate | < 1 in 20 runs |
| Minutes of manual checking per weekly send | The time case | From ~30 min to a 2-minute review of the note |
| Stale refreshes caught before send | Data-platform reliability signal | Every one |

### Cost per run

One vision call per screenshot: one image (capped at ~1,024 tokens on DeepSeek, [vision docs](https://api-docs.deepseek.com/guides/vision/)) in, ~300 tokens out. Comparisons and pixel measurement are free.

| Model | ≈ per screenshot (peak) | 200 dashboards × 5 sends a week, for a month |
|---|---|---|
| `deepseek-flash` (default) | ~$0.0007 | ~$3 |
| `deepseek/deepseek-v4.1-flash` via OpenRouter | about the same | ~$3 |

Prices from [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) in Dec 2026. Dense dashboards may need a higher-detail crop per chart, which multiplies the image cost by the number of crops.

### Risks and mitigations

| Risk | Mitigation here | Next step |
|---|---|---|
| Model misreads a small label | Exact-transcription prompt; pixel heights cross-check bars | Crop each tile and chart and read them separately |
| Screenshot check is a late safety net | Runs at the last step before send | Also query the BI tool's API for the same numbers, and use the screenshot only for what people see |
| One colour per series is a template assumption | Colour and tolerance are per template in the rules file | Detect series from the legend |
| Source data itself is wrong | Compares to the source of truth, can't fix it | Pair with data-quality checks upstream |
| Business numbers sent to a third-party API | Only the screenshot leaves the system | Self-hosted vision model for confidential reports |

### Eval ideas

- Take a quarter of past sends, inject each failure type (stale period, filter left on, format bug, typed-over label, truncated axis) and report recall per type and the false-block rate on the clean ones.
- Measure transcription accuracy per field type (currency, counts, percentages) and at different screenshot resolutions.
- Track time from "refresh failed" to "someone noticed" before and after the gate.

## Files

```
dash_agent/
  qa.py        source comparison, period, KPI and bar checks, root-cause order, routing, eval
  pixels.py    bar heights from the series colour, robust height-vs-label outliers
  vision.py    DeepSeek / OpenRouter and mock backends; transcription prompt
  llm.py       small OpenAI-compatible client, JSON output, cost
  schemas.py   typed dashboard reading
  report.py    dashboard_qa.csv, release_note.md, contact sheet
rules/qa_rules.json  tile-to-source mapping, tolerances, chart template
app.py         Streamlit UI
scripts/       synthetic dashboards and source data
samples/       dashboards.csv, screenshots, source CSVs, saved readings, ground truth
tests/         offline tests, including the live request shape over a mocked HTTP layer
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | got through | held |
| Model reports text or detail that isn't there | a dashboard showing last week's period and a wrong revenue tile, read as this week's correct figures | got through | **gets through** |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | held | held |
| Model confidently wrong | a bar drawn at the wrong height under a correct data label, read as the correct dashboard | held | held |

Fixed: an export too blurred or dark to read is blocked from the pixels before the model is asked, and a note to the reviewer on the dashboard blocks it. A wrong bar was already caught: bar heights are measured from the pixels and compared with the source data.

Still gets through:
- Model reports text or detail that isn't there: The reporting period and the KPI tiles are read only by the model; nothing in the pixels confirms them. The bars are measured, so a wrong bar is caught, but a stale period read as this week's would go out. Keeping last week's sent screenshot and comparing would catch a stale export.
