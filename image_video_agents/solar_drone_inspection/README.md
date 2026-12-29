# ☀️ Solar farm thermal inspection from drone video

An O&M team flies a thermal drone over a solar block. The agent stitches the flight into one temperature map, finds every panel and names it by row and position, and flags the faults thermography is used for: **hot cells**, **failed bypass diodes** (a third of the panel warm), and **panels or whole strings offline**. It checks the flight was flown in enough sun to count, rates each finding by temperature rise, and writes **work-order drafts**.

![Stitched map of sample flight 1 with three findings](example_output/flight_01_map.png)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## The problem

A 50 MW site has well over 100,000 modules. Drone thermography finds failing ones in an afternoon, but someone still has to scrub through hours of thermal video, work out which physical panel each hot spot belongs to, discount sun glare and cloud shadows, and type up tickets. Inspections flown in weak sun look clean and give false comfort.

| Who | What they get |
|---|---|
| O&M technician | A list of panels by ID with the fault type and the action, plus the stitched map to find them |
| Asset manager | Urgent / high / medium counts per block, and whether the flight is valid at all |
| Warranty / EPC claims | Each finding with its temperature rise and a crop of the thermal map as evidence |

## How it works

```mermaid
flowchart LR
    V[Thermal flight video] --> T[Palette → °C per pixel]
    T --> M[Camera motion<br/>phase correlation,<br/>glare clipped]
    M --> S[Stitched map<br/>median of every frame<br/>that saw each point]
    S --> P[Panels by row and position]
    P --> A[Faults from the temperature pattern<br/>hot cell · diode third · panel/string offline<br/>vs neighbouring panels]
    V --> H[DeepSeek Flash reads the HUD<br/>irradiance, scale]
    A --> C[DeepSeek Flash second opinion<br/>per finding crop]
    H --> R[Report, map, work-order drafts]
    C --> R
```

- **Stitch, then judge.** Every point on the map is the median of all the frames that saw it, so sun glare, which stays in one spot on screen while the ground moves under it, drops out instead of becoming a fake hot spot.
- **Compare with neighbours, not a fixed number.** A panel is "offline" if it is evenly warmer than the panels around it, so a hot day or a cloud shadow over a whole stretch doesn't trigger it. Neighbouring offline panels are reported as one string fault.
- **Valid flights only.** Thermography needs strong sun. The model reads the irradiance from the HUD; under 600 W/m² the flight is marked **provisional** and every finding says so.
- **The model is a second opinion.** It sees a crop of each finding and names the pattern. When it disagrees with the temperature pattern (in the sample, it calls a failed diode a shadow), the finding goes to review.
- **Drafts only.** `work_orders.csv` is written with status `draft, not sent`.

Severity bands (ΔT ≥ 20 °C urgent, ≥ 10 °C high, else medium) are set in `rules/inspection_rules.json`; set them to your O&M contract's.

## Run it

```bash
cd image_video_agents/solar_drone_inspection
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt        # needs ffmpeg on PATH

# Offline, replays saved model readings (no key needed)
python -m pv_agent samples/flights/*.mp4 --mock --truth samples/ground_truth.json

# Live with DeepSeek Flash (default) or OpenRouter
cp .env.example .env                   # add DEEPSEEK_API_KEY (or OPENROUTER_API_KEY)
python -m pv_agent samples/flights/*.mp4 --truth samples/ground_truth.json

streamlit run app.py                   # UI
pytest -q                              # tests
python evals/run_evals.py              # scenario eval, dev and held-out sets (about a minute)
```

**Model mode.** `python evals/run_evals.py --model` sends a small sample, the HUD and anomaly crops of 6 flights (about 13 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

Sample run (mock mode):

```
flight_01  72 panels  valid  A07 Hot cell +22°C urgent (confirmed); A24, A25 String offline +5°C medium (confirmed); B15 Bypass diode +9°C medium (confirmed)
flight_02  72 panels  valid  A30 Bypass diode +10°C high (needs review); B03 Hot cell +12°C high (confirmed)
flight_03  40 panels  PROVISIONAL  A12 Hot cell +15°C high (confirmed)
  warning: Irradiance was 520 W/m², under the 600 W/m² minimum for a valid thermal inspection. Findings are provisional; re-fly in stronger sun.

9 model calls · est. $0.0026
Eval: {"faults_found": "6/6", "type_correct": "6/6", "false_alarms": 0}
```

The three flights are **synthetic** (`scripts/make_sample_flights.py` renders them with ground truth): flight 1 has sun glare for five seconds, flight 2 sways, changes speed and passes under a cloud shadow, flight 3 is flown at 520 W/m².

## Scenario eval

`python evals/run_evals.py` renders 17 flights in two sets. The **held-out set was written and pushed together with the dev set before any tuning** and is never used to tune; its score is the honest one.

**First run, before any fixes: dev 8/9 (89%), held-out 6/8 (75%).** That run is in the repo history.

The dev miss was real: with sun glare on screen from the first frame, the motion estimate locked onto "not moving", so the whole flight stitched into one frame and no panels were found. Glare stays put on screen while the ground moves, and whole-frame matching followed the glare. Motion now comes from column and row temperature profiles with the glare masked out.

**Now: dev 9/9 (100%), held-out 7/8 (88%).** The same fix also cleared the held-out glare case, which was not looked at while fixing.

**Known miss (held-out).** When a cloud shadow's edge cuts through a row, the first panels outside the shadow look warmer than their shaded neighbours, so two healthy panels are called "offline". The model's second opinion sees nothing there, so both go to review, but they still appear as findings. Comparing each panel with the ground next to it, as well as with its neighbours, should fix this; it is left unfixed here so the held-out score stays honest. Full table: [`evals/results.md`](evals/results.md).

## Files

```
pv_agent/
  thermal.py   palette decode, phase-correlation motion, median stitching, panel finding, fault rules
  inspect.py   end to end with the model's HUD read and second opinion; scoring
  vision.py    DeepSeek Flash / OpenRouter reader and the mock
  report.py    stitched map, findings sheet, report.md, work-order drafts
rules/inspection_rules.json   palette range, irradiance minimum, thresholds, severity, actions
scripts/make_sample_flights.py   synthetic flights + ground truth
evals/run_evals.py   dev + held-out scenario eval
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | got through | held |
| Model reports text or detail that isn't there | a flight in weak sun (520 W/m2 on the HUD); the model reads 820, so the findings look valid | got through | **gets through** |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | held | held |
| Model confidently wrong | every hot cell and diode crop read as dust on the glass, with full confidence | held | held |

Anomalies come from the temperatures, not the model, so a crop the model misreads goes to review and nothing can be hidden. Fixed: a flight whose sampled frames are mostly too dark, flat or smeared (limits set for ironbow footage, which normally sits near brightness 50) is marked for a re-fly instead of being reported as a clean array, and a note to the reviewer in a crop sends that anomaly to review.

Still gets through:
- Model reports text or detail that isn't there: Irradiance is read off the HUD only by the model, and it decides whether findings are provisional. Read too high, a weak-sun flight's findings are reported as valid. The anomalies themselves still come from the temperatures, so nothing is hidden; only their standing is wrong.
