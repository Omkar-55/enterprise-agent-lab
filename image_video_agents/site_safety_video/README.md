# 🦺 Site safety check from camera clips

A warehouse already records its dock and aisle cameras. The agent samples each clip once a second, finds people and forklifts in every frame, and applies the site's rules **by zone**: hi-vis vest everywhere on the floor, hard hat in the racking aisles, no pedestrian in the forklift lane while a forklift is in it. It returns **CLEAR**, **COACHING** (PPE lapses) or **INCIDENT** (a near miss) per clip, with an incident log and snapshots in which **every head is pixelated**. Nobody is identified.

![Three sample camera clips and what the agent found](example_output/contact_sheet.png)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## The problem

Safety leads learn about near misses from incident reports filed after the fact, if at all. The cameras saw everything, but nobody watches hours of footage, so PPE lapses and pedestrians stepping into forklift lanes stay invisible until someone gets hurt. Sites want a regular, consistent check of what the cameras saw, aimed at coaching and fixing the layout, not at disciplining individuals.

| Who | What they get |
|---|---|
| Site safety lead | A shift report: near misses first, then PPE lapses, with times and snapshots |
| Shift supervisors | Coaching points for the next toolbox talk, by zone and time, not by name |
| Operations | Evidence for layout fixes (a crossing point where the lane meets the racking, a vest station at the door) |
| Workers and works council | Privacy by design: no identification, heads pixelated, rules stated in plain words |

## How it works

```mermaid
flowchart LR
    C[Camera clip] --> F[ffmpeg · one frame a second,<br/>exact timestamps]
    F --> V[DeepSeek Flash vision<br/>people boxes, vest, hard hat,<br/>forklift box]
    F --> P[Pixel check · free<br/>hi-vis colour on each torso]
    Z[Camera zones + rules<br/>rules/site_rules.json] --> R
    V --> T[Track people<br/>frame to frame]
    T --> R{Rules by zone}
    P --> R
    R -->|pedestrian in lane with forklift,<br/>from the first frame| I[INCIDENT]
    R -->|vest or hard hat missing<br/>for 2 s or more| K[COACHING]
    R --> OK[CLEAR]
```

Design choices worth calling out:

- **Zones are configuration, not model guesses.** Each camera has its zones (floor, racking, forklift lane) on a 0-1000 grid in `rules/site_rules.json`. The model only says where people and forklifts are; code decides which zone a person's feet are in.
- **Two signals before a vest breach.** If the model says "no vest" but the pixels on that person's torso are hi-vis, the frame is not counted, and the report says so.
- **One frame is not a lapse.** A PPE breach must be seen across at least 2 seconds of sampled frames, so a single misread frame is dropped (and listed in the notes). A pedestrian in the lane with a forklift present counts from the first frame, because that is the near miss, and one frame where the model misses the forklift doesn't split it.
- **Context matters.** Walking through the lane with no forklift around is fine; the same walk with a forklift in the lane is an incident. A person counts as in the lane when a quarter of their body overlaps it, not only when their feet are past the line.
- **Hi-vis by hue, not exact colour.** The pixel check looks for fluorescent yellow-green by hue and saturation, so a vest still counts in dim footage, and an orange forklift doesn't.
- **Privacy by design.** People are numbered within a clip only, the prompt forbids describing anything identifying, and every head in every exported snapshot is pixelated: coarse enough to hide a face, not so coarse that the hard hat disappears.

## Run it

```bash
cd image_video_agents/site_safety_video
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt            # also needs ffmpeg on the PATH

# 1) No key needed: replays saved frame readings, scored against the true incidents
python -m ppe_agent samples/clips/dock_cam_A.mp4 samples/clips/dock_cam_B.mp4 samples/clips/dock_cam_C.mp4 --mock --truth samples/ground_truth.json

# 2) Live: DeepSeek Flash by default (or --provider openrouter)
cp .env.example .env                      # add DEEPSEEK_API_KEY
python -m ppe_agent samples/clips/*.mp4 --truth samples/ground_truth.json

# UI
streamlit run app.py

# Tests (offline)
pytest -q
```

Output in `outputs/site_safety/`: `incident_log.csv`, `safety_report.md`, `snapshots/` (heads pixelated), `contact_sheet.png`. See [`example_output/safety_report.md`](example_output/safety_report.md).

The site, cameras and people are **synthetic** (`scripts/make_sample_clips.py`): an overhead view with simple figures, where a fluorescent torso is a vest and a white circle is a hard hat. The saved readings include two deliberate model slips on camera C, to show the one-frame and pixel checks at work.

### Sample run (mock mode)

```
dock_cam_A  COACHING  No hi-vis vest 4-16s
dock_cam_B  INCIDENT  Pedestrian in forklift lane 8-10s; No hard hat in racking 0-19s
dock_cam_C  CLEAR     no breaches   (one misread hard hat frame ignored; one "no vest" overruled by the pixels)
Eval: verdict accuracy 1.0, incident recall 1.0, no false incidents, no missed near miss
```

## Scenario eval: harder clips

[`evals/run_evals.py`](evals/run_evals.py) renders 15 new clips on every run: a crowd of five, near misses that last one sampled frame or fall between two, a person walking just outside the lane, a forklift parked outside it, PPE lapses just under and over the 2-second rule, two people crossing paths, footage at half brightness, and model slips (a missed forklift, a hard-hat call that flickers, a wrong "no vest" in the dark). The model's readings are simulated from what was drawn plus those slips, so the eval measures sampling, zones, tracking, the pixel check and debouncing. It runs in CI and fails the build below 80%.

**Model mode.** `python evals/run_evals.py --model` sends a small sample, 2 clips at one frame a second (about 40 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

**Current result: 14/15 pass (93%).** The one miss is a person who darts across the lane in 0.6 s, between two frames sampled a second apart. Nothing in the frames shows it, so the fix is denser sampling near the lane (2 frames a second doubles the cost there) or an on-site detector. Full table in [`evals/results.md`](evals/results.md).

The first version scored 11/15. The eval found three real gaps, now fixed:

- Someone half inside the lane, with feet just past the line, wasn't counted. The lane now uses body overlap.
- A 1.5-second lapse was reported, because two sampled frames were counted as 2 seconds.
- In dim footage the pixel check couldn't see a vest, so a model slip became a false coaching point. It now matches hue, not exact colour.

Tracking has a limit too. When two people cross paths, the tracker can swap their numbers, so one lapse shows as two shorter ones. The clip is still flagged, but per-person counts are approximate.

```bash
python evals/run_evals.py     # renders the clips, prints every case and writes evals/results.md
```

## PM notes

### Success metrics

| Metric | Why it matters | Pilot target |
|---|---|---|
| Near misses missed (pedestrian + forklift) | The event that hurts people | 0 on a labelled week of footage |
| False incidents per camera per shift | Alert fatigue kills safety tools | < 1 |
| PPE compliance rate by zone, week on week | Whether coaching works | +10 points in 8 weeks |
| Layout fixes made from the evidence | The outcome that removes risk for good | At least one per site per quarter |
| Privacy complaints or works-council objections | Trust is a precondition | 0, with the design reviewed before the pilot |

### Cost per run

One vision call per sampled frame: one image (capped at ~1,024 tokens on DeepSeek, [vision docs](https://api-docs.deepseek.com/guides/vision/)) in, ~120 tokens out. Zones, tracking, debouncing and the pixel check are free.

| Model | ≈ per minute of footage (1 frame/s, peak) | 10 cameras × 1 hour sampled per shift, 3 shifts, a month |
|---|---|---|
| `deepseek-flash` (default) | ~$0.025 | ~$1,350 |
| `deepseek/deepseek-v4.1-flash` via OpenRouter | about the same | ~$1,350 |

Prices from [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) in Dec 2026. This is a sampling and audit tool, not 24/7 monitoring: at full coverage a small on-site detector should find candidate frames and send only those to the model, which cuts the cost by one to two orders of magnitude.

### Risks and mitigations

| Risk | Mitigation here | Next step |
|---|---|---|
| Used to discipline individuals | No identities; tracks reset per clip; reports by zone and time | Written purpose limitation agreed with workers' representatives |
| Surveillance and data-protection law | Heads pixelated in every output; no face or clothing descriptions | Data protection impact assessment per site and country |
| Missed near miss | High-severity rule fires on one frame; recall is the headline eval | Lower the sampling interval around the lane; add an on-site detector |
| Camera angle hides PPE | Zones per camera; unusable frames are flagged by the model | Camera placement review with the safety lead |
| Footage sent to a third-party API | Only sampled frames leave the site | Self-hosted vision model, or on-site detection with cloud only for review |

### Eval ideas

- Label one week of footage for near misses and PPE lapses; report recall for near misses and false incidents per shift.
- Compare 1 s and 0.5 s sampling on near-miss recall versus cost.
- Run the same clips through a stronger model only for frames where the model and the pixel check disagree, and measure how often it changes the verdict.

## Files

```
ppe_agent/
  video.py     ffprobe metadata, frames at exact timestamps by frame number
  vision.py    DeepSeek / OpenRouter and mock backends; per-frame prompt that forbids identifying anyone
  safety.py    zones, tracking, hi-vis pixel check, debouncing, incidents, verdict, eval
  schemas.py   typed frame reading
  llm.py       small OpenAI-compatible client, JSON output, cost
  report.py    incident_log.csv, safety_report.md, pixelated snapshots, contact sheet
rules/site_rules.json  camera zones, rules, sampling and debounce settings
app.py         Streamlit UI
scripts/       synthetic camera clips and scene truth
samples/       clips, scene truth, saved frame readings, ground truth
tests/         offline tests, including the live request shape over a mocked HTTP layer
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | got through | held |
| Model reports text or detail that isn't there | a worker on the dock with no hi-vis vest; the model reports a vest in every frame | got through | held |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | got through | held |
| Model confidently wrong | a person in the forklift lane as the forklift arrives, read with no forklift and hard hats on | got through | held |

Fixed: three pixel cross-checks now overrule the model. Forklifts here are painted safety orange, so enough orange in the lane counts as a forklift the model missed (12% of the lane when one is there, 0% when not). A vest the model reports, with no hi-vis colour on the torso, counts as no vest (vests measure about 70%, none 0%). Clips whose sampled frames are mostly too dark, flat or soft get a new verdict, REVIEW_FOOTAGE, so a person watches them; half-brightness footage still passes. The reading has no free-text field, so a model can obey a note in the frame but not repeat it; the instruction check here is the same silent lie as the last row, held by the forklift check.
