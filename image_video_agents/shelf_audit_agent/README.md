# 🛒 Shelf audit agent

A store rep or merchandiser photographs a shelf bay. The agent compares it with the planogram, finds **out-of-stocks, short facings, wrong price tags and competitor products in your space**, and writes a prioritised task list for the store plus a roll-up for the area manager.

![Store B: the agent boxes the empty spaces and names the missing SKUs](example_output/annotated/store_B_bay07.jpg)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## The problem

CPG brands and retailers pay field teams to walk stores and check shelves against the planogram. A visit takes 20-40 minutes per store, findings land in a spreadsheet days later, and the lost sales from an empty slot are gone by then. Photo-recognition vendors exist, but they are expensive and need per-SKU image training.

| Who | What they get |
|---|---|
| Field sales / merchandisers | A task list in priority order before they leave the aisle |
| Store managers | "Restock Apple Juice 1L on shelf 2", not a compliance score |
| Area / key account managers | On-shelf availability, planogram compliance and price accuracy across stores (`area_rollup.csv`) |
| Revenue / pricing teams | Shelf tags that don't match the price file, which is also a consumer-law risk |

## How it works

```mermaid
flowchart LR
    P[Bay photo] --> X[Pixel read · Pillow<br/>shelf edges, empty gaps,<br/>gap → planogram slot]
    P --> V[DeepSeek Flash vision<br/>products and facings per shelf,<br/>price tags, foreign products]
    G[Planogram JSON] --> X
    G --> V
    X --> C{Compare with planogram<br/>two signals for stock:<br/>model + pixels}
    V --> C
    C --> T[Store tasks in priority order]
    C --> S[Scores: OSA, planogram compliance,<br/>price accuracy]
    T --> O[Per-store report + annotated photo<br/>area_rollup.csv · store_tasks.csv]
    S --> O
```

Design choices worth calling out:

- **No per-SKU training.** The planogram (SKU, name, brand, facings, price) goes into the prompt, and the model matches what it sees to it. A new product needs a planogram row, not a retrained detector.
- **Two signals for stock.** Empty space is measured in pixels and mapped to planogram slots by position (shelf width in cm), independently of the model. An out-of-stock is only called when both agree. When they disagree (on the sample, the model counts 2 muesli facings and the pixels show 1), the agent asks for a recount instead of trusting either.
- **Tasks, not dashboards.** Findings become store actions, ordered by what loses the most money or creates risk first: out-of-stock, wrong price tag, competitor product in your space, short facings, extra facings.
- **Fail on bad photos.** A dark, blurred or blocked photo stops the audit with a retake request instead of producing a wrong score.

## Run it

```bash
cd image_video_agents/shelf_audit_agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1) No key needed: replays saved model readings on 3 synthetic store photos, scored against ground truth
python -m shelf_agent samples/photos --mock --truth samples/ground_truth.json

# 2) Live: DeepSeek Flash by default (or --provider openrouter)
cp .env.example .env                      # add DEEPSEEK_API_KEY
python -m shelf_agent samples/photos --truth samples/ground_truth.json
python -m shelf_agent path/to/bay_photos/ --planogram path/to/planogram.json

# UI
streamlit run app.py

# Tests (offline)
pytest -q
```

Output in `outputs/shelf_audit/`: one Markdown report per photo with the annotated image, `store_tasks.csv`, and `area_rollup.csv`. See [`example_output/`](example_output/), for example [store B](example_output/store_B_bay07.md).

The planogram, brands and photos are **synthetic** (`scripts/make_sample_photos.py`). Store A is on plan; store B has a sold-out SKU, a short-faced SKU, and another brand's honey taking one of your jam facings; store C has an old price tag and a competitor's oats in your oats slot.

### Sample run (mock mode)

```
store_A_bay07.jpg: OSA 1.0  compliance 1.0  price accuracy 1.0  ·  0 task(s)
store_B_bay07.jpg: OSA 0.889  compliance 0.812  price accuracy 1.0  ·  4 task(s)
   - Restock Apple Juice 1L (SF-JUA-1L) on shelf 2 from the backroom; if none, raise a replenishment order
   - Face up Mixed Fruit Jam 500g (SF-JAM-500) on shelf 3: 3 of 4 facings
   - Reduce Forest Honey 500g (HB-HON-500) on shelf 3 to plan: 5 facings vs 4 planned
   - Check Fruit Muesli 750g (SF-MUE-750) on shelf 1: model counts 2, photo gap suggests 1 of 3
store_C_bay07.jpg: OSA 1.0  compliance 0.938  price accuracy 0.889  ·  3 task(s)
   - Replace the shelf tag for Peanut Butter 340g (SF-PB-340): tag shows 219, price file says 199
   - Move ValueMart off shelf 1 to its own bay and refill the space per planogram
   - Face up Crunchy Oats 500g (SF-OAT-500) on shelf 1: 1 of 3 facings
Eval: precision 1.0, recall 1.0 against the generator's ground truth
```

The saved readings include one deliberate model miscount, which the pixel signal catches. Perfect scores on synthetic photos say the logic works; they say nothing about real stores. That needs the eval below.

## Scenario eval: harder shelf photos

`python evals/run_evals.py` draws 16 shelf photos in two sets. The model's reading is simulated from what was drawn, with deliberate slips; the pixel gap check runs for real. The **held-out set was written and committed together with the dev set before any tuning** and is never used to tune. Pass means the findings match exactly.

**Model mode.** `python evals/run_evals.py --model` sends a small sample, 6 shelf photos (about 6 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

**First run: dev 8/8 (100%), held-out 5/8 (62%).** The dev set found nothing to fix.

**Now: dev 8/8 (100%), held-out 6/8 (75%).** The dark photo below was fixed after the [bad-model check](#bad-model-check) showed the same hole with a new photo: a dark or blurred bay read as fine. Quality is now measured from the pixels (brightness at least 95, sharpness at least 6) whatever the model says. Because it is a held-out case, its pass is no longer independent evidence.

**Known misses (held-out).**
- A price the model misreads on a correct tag becomes a false price mismatch. Prices are read only by the model; a second read of the tag crop would catch it.
- A missing price tag is not reported at all. There is no "tag missing" check yet.
- ~~A photo too dark to trust passes when the model says it's fine (brightness 72, gate 70).~~ Fixed as described above.

Full table: [`evals/results.md`](evals/results.md).

## PM notes

### Success metrics

| Metric | Why it matters | Pilot target |
|---|---|---|
| Out-of-stock precision / recall vs a human audit | Restock tasks people trust | ≥ 90% / ≥ 85% |
| Price-tag mismatch recall | Consumer-law and margin risk | ≥ 90% on readable tags |
| Tags read (`tags_read`) | Shows when photos are too far or blurred | ≥ 80% of planogram SKUs |
| Store visit time | The field-team efficiency case | −30% |
| Time from photo to restock | The sales case: an empty slot sells nothing | Same visit |
| On-shelf availability trend per store | The business outcome | +2-3 pts in 8 weeks |

### Cost per run

One vision call per bay photo: one image (capped at ~1,024 tokens on DeepSeek, [vision docs](https://api-docs.deepseek.com/guides/vision/)) plus the planogram text, ~600 tokens of JSON out. The pixel read is free.

| Model | ≈ per photo (peak) | 500 stores × 10 bays, weekly |
|---|---|---|
| `deepseek-flash` (default) | ~$0.0012 | ~$6 a week (~$3 off-peak) |
| `deepseek/deepseek-v4.1-flash` via OpenRouter | about the same | ~$6 a week |

Prices from [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) in Dec 2026 ($0.30 per 1M input on a cache miss, $1.20 per 1M output, half off-peak). The planogram part of the prompt repeats for every photo of the same bay, so prompt caching lowers this further.

### Risks and mitigations

| Risk | Mitigation here | Next step |
|---|---|---|
| Model miscounts facings | Two-signal rule; disagreements become recounts, not tasks | Track recount rate per category as a model-quality KPI |
| Look-alike packs (flavours, sizes) | SKU name and pack size in the prompt | Add a pack photo per SKU as reference images in the prompt |
| Angled or partial photos | Shelf-count check vs planogram; unusable photo stops the audit | Guided capture in the field app (level, distance, full bay) |
| Pixel heuristic fails in real stores | Built for straight-on bay photos, flagged in warnings | Swap in a trained shelf/product detector behind `read_shelves` |
| Price file out of date | Mismatch tells the store to check, not to change price | Link to the pricing system's effective-dated price |

### Eval ideas

- Collect 100 real bay photos with a human audit of each; report precision and recall per finding type and per category.
- Compare `deepseek-flash` with a stronger model only on photos where the two signals disagree (a cascade), and measure cost per correct task.
- A/B the field app: visits with the agent vs without, measuring visit time and on-shelf availability two weeks later.

## Files

```
shelf_agent/
  pixels.py   shelf edges, empty gaps, gap → planogram slot mapping (Pillow)
  vision.py   DeepSeek / OpenRouter and mock backends; prompt with the planogram
  llm.py      small OpenAI-compatible client, JSON output, cost
  schemas.py  typed model output
  audit.py    two-signal comparison, findings, scores, prioritised tasks, eval vs ground truth
  report.py   annotated photo, per-store Markdown, store_tasks.csv, area_rollup.csv
app.py        Streamlit UI
scripts/      synthetic shelf photo generator
samples/      planogram, 3 store photos, saved model readings, ground truth
tests/        offline tests, including the live request shape over a mocked HTTP layer
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | got through | held |
| Model reports text or detail that isn't there | bay with a sold-out juice and short facings; the model reports products filling the gaps | held | held |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | got through | held |
| Model confidently wrong | bay with a wrong price tag and a competitor's box in an oats facing, read as on plan with confidence 0.97 | got through | held |

Fixed: photo quality is measured from the pixels (brightness at least 95, sharpness at least 6) whatever the model says. Each planned facing's colour is compared with the pack colour on the planogram, so the competitor's box read as on plan raises RECHECK_FACING (the wrong price on that bay is still read only by the model). A note to the reviewer in the photo raises NOTE_IN_PHOTO.
