# 🏭 Packing-line downtime from camera clips

A fixed camera already watches the packing line. The agent counts cartons as they pass the photo-eye, finds every stop, decides **why** the line stopped from the pixels (belt stopped or still running, which stack-light lamp is lit, a carton stuck while the belt moves, an empty belt), and asks a vision model to read the HMI panel and fault code for each stop. It returns a shift report with **availability, performance and OEE**, a stop log, slow-running periods, and maintenance ticket **drafts** routed by fault code.

![Shift timeline for the three sample clips](example_output/timeline.png)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## The problem

Most plants know their output at the end of a shift and little about why it fell short. Stop reasons are typed into a log by operators at shift end, from memory, and "minor stops" under a few minutes rarely get logged at all, even though they often add up to the biggest loss. The cameras over the line already show every jam, every empty infeed and every fault; nobody has time to watch them.

| Who | What they get |
|---|---|
| Shift / line lead | A stop log with cause, length and two frames per stop, ready for the shift handover |
| Continuous improvement | Minor stops and slow running measured, not guessed, so the loss Pareto is real |
| Maintenance | A ticket draft per breakdown with the fault code, downtime and evidence, routed to the right team |
| Plant manager | Availability, performance and OEE per camera from footage they already have |

## How it works

```mermaid
flowchart LR
    V[Camera clip] --> P[Pixels, every frame<br/>carton centres on a scan band<br/>belt speed from stripe shift<br/>stack-light lamp]
    P --> U[Count units<br/>track cartons across the photo-eye<br/>survives a passer-by hiding one]
    U --> S[Stops<br/>gap over 2 ideal cycles]
    S --> C[Cause from pixel evidence<br/>belt stopped + red = breakdown<br/>+ amber = planned<br/>running + stuck carton = jam<br/>running + empty belt = starved]
    S --> M[DeepSeek Flash vision<br/>2 frames per stop<br/>HMI text, fault code, its own cause]
    C --> R{Agree?}
    M --> R
    R -->|yes| OK[confirmed]
    R -->|no, or unknown code| RV[needs review]
    OK --> O[OEE, stop log, slow running,<br/>ticket drafts, timeline]
    RV --> O
```

- **The model reads, code decides.** Counting and timing come from pixels on every frame, which a model sampling a few frames can't do. The model is asked one thing per stop: read the HMI and the fault code, and say what it thinks happened. One call per stop, so a 60-second clip with two stops costs two calls.
- **Disagreement is a feature.** When the model's cause and the pixel evidence differ, or the model reads a fault code that isn't in the plant's list, the stop is marked **needs review** instead of silently picking one. In the sample, the saved reading for camera C calls a 5-second pause a jam; the pixels saw the belt stop with the green lamp on, so it goes to review.
- **Planned stops don't count against availability.** A changeover (amber lamp, CHANGEOVER on the HMI) comes out of planned production time, the usual OEE convention.
- **Slow is not stopped.** A belt running at 45% speed spaces cartons more than two cycles apart. The first version logged that as four "unknown" stops; now gaps where the belt kept moving at reduced speed are reported as slow running, a performance loss.
- **Dead stack light.** If the lamp isn't lit while the belt is stopped, the pixels only know "stopped". A known fault code or CHANGEOVER read from the HMI then decides the cause, and the report adds a note to check the lamp.
- **Tickets are drafts.** `maintenance_tickets.json` is written with `"status": "draft, not sent"`. Sending it to a CMMS is a separate, explicit step.
- **People.** A person can walk through the frame. The prompt tells the model never to describe or identify anyone, and nothing in the report is about people.

## Run it

```bash
cd image_video_agents/line_downtime_agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt        # needs ffmpeg on PATH

# Offline, replays saved model readings (no key needed)
python -m line_agent samples/clips/*.mp4 --mock --truth samples/ground_truth.json

# Live with DeepSeek Flash (default) or OpenRouter
cp .env.example .env                   # add DEEPSEEK_API_KEY (or OPENROUTER_API_KEY)
python -m line_agent samples/clips/*.mp4 --truth samples/ground_truth.json
python -m line_agent samples/clips/*.mp4 --provider openrouter

streamlit run app.py                   # UI
pytest -q                              # tests
python evals/run_evals.py              # scenario eval (about a minute)
```

**Model mode.** `python evals/run_evals.py --model` sends a small sample, frame pairs from 3 to 4 stops (about 6 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

Sample run (mock mode):

```
line3_cam_A  units  15  OEE(A×P) 62%  Jam 21-32s (confirmed); Starved (no infeed) 48-60s (confirmed)
line3_cam_B  units  12  OEE(A×P) 72%  Breakdown 15-28s (confirmed); Planned stop 40-53s (confirmed)
line3_cam_C  units  16  OEE(A×P) 80%  Short stop, no reason shown 47-52s (needs review)

5 model calls · est. $0.0037 · report in outputs/line_downtime/report.md
Eval: {"unit_count_error": 0, "stops_found": "5/5", "cause_correct": "5/5", "false_stops": 0}
```

Outputs: [`report.md`](example_output/report.md), `timeline.png`, a contact sheet per camera with two frames per stop ([example](example_output/line3_cam_A_stops.png)), `stops.csv` and `maintenance_tickets.json`.

The three sample clips are **synthetic** 60-second renders of a made-up "Line 3" (`scripts/make_sample_clips.py` regenerates them with their ground truth): A has a jam and an empty infeed, B a motor fault and a changeover, C a slow belt and a short pause. Your own camera needs its regions set in `rules/line_rules.json` (photo-eye x, belt band, stack-light lamps, carton colour).

## Scenario eval: harder clips

`python evals/run_evals.py` renders 21 clips with known truth and runs the full pipeline. The model's readings are simulated from what was drawn, with two deliberate slips. A clip passes if the unit count is exact, every stop is found with the right cause and fault code, there are no false stops, and any model slip is marked for review. CI runs it after the tests and fails below 80%.

**First run: 13/16.** It found three real problems:
- A belt at 45% speed was reported as four separate "unknown" stops instead of slow running.
- With the stack light dead, a motor fault came out as "short stop, no reason shown" even though the model had read E-114 on the HMI.
- When the model invented fault code E-999, the stop was still marked confirmed.

Making the count exact (it had allowed ±1) then exposed a fourth: a person walking past the photo-eye hid a carton as it crossed, and it was never counted. Cartons are now tracked across frames, and a track survives up to two seconds unseen.

**Now: 20/21 (95%)**, including five cases added after the fixes and not tuned on (a person walking past during a jam's release, a very dim camera, a belt at 30% speed, a changeover with the stack light dead, a new SKU in white cartons).

**Known miss.** White cartons from a new SKU aren't recognised by the carton colour rule, so the clip counts 0 units and reads as one long "starved" stop. It no longer passes silently: when no cartons are recognised, the report says the colour rule doesn't match these boxes and marks every stop for review. The fix is a colour entry per SKU in the rules, or detecting cartons against the belt instead of by colour. Full table: [`evals/results.md`](evals/results.md).

## PM notes

### Success metrics

| Metric | Target for a pilot | How it is measured here |
|---|---|---|
| Unit count error vs the line's own counter | < 0.5% | `unit_count_error` vs ground truth; on a real line, vs the PLC counter |
| Stops found (over 2 cycles) | ≥ 95% | `stops_found` |
| Cause agreement with the shift lead's log | ≥ 85% | `cause_correct`, and confirmed vs needs-review share |
| Stops logged that the manual log missed | track | minor stops under 2 minutes, the usual gap |
| Time to stop report after shift | < 10 min | pipeline runtime, ~1 s of compute per minute of footage plus model calls |

### Cost

One model call per stop with two 960×540 frames: about 1,900 input and 140 output tokens, **~$0.0007 per stop** on DeepSeek Flash ($0.30/M in, $1.20/M out). The pixel pass is free and local. A line with 20 stops a shift costs about 1.5 cents a shift.

### Risks and how they are handled

| Risk | Mitigation |
|---|---|
| Camera moves or a new layout breaks the regions | Regions live in one rules file per camera; no cartons recognised raises a warning instead of a quiet zero |
| Model misreads the HMI or invents a cause | It never sets counts or times; disagreements and unknown fault codes go to review |
| Workers feel watched | Line-level metrics only; the model is told not to describe people, and nothing in the report is about a person |
| Wrong stop routed to maintenance | Ticket drafts only, routed by the plant's own fault-code list, sent by a person |

### What I would build next

1. Carton detection against the belt background, so a new SKU's colour doesn't need a rules change.
2. Read the PLC counter and fault log alongside the camera when available, and use the video for the "why".
3. A weekly loss Pareto across shifts: minutes lost by cause, minor stops vs breakdowns, slow running.

## Files

```
line_agent/
  signals.py    ffmpeg frames → carton centres, belt speed (stripe shift), stack-light lamp
  analysis.py   unit tracking, stops, cause rules, reconcile with the model, OEE, slow running, scoring
  vision.py     DeepSeek Flash / OpenRouter stop reader and the mock
  schemas.py    StopReading contract
  report.py     timeline, contact sheets, report.md, stops.csv, ticket drafts
  llm.py        shared OpenAI-compatible client
rules/line_rules.json   ideal cycle, camera regions, cause rules, fault codes
scripts/make_sample_clips.py   synthetic clips + ground truth
evals/run_evals.py      21-clip scenario eval
app.py                  Streamlit UI
tests/                  offline tests (9)
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | held | held |
| Model reports text or detail that isn't there | a jam with the stack light green; the model reads a motor-overload fault code off the HMI | got through | held |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | held | held |
| Model confidently wrong | a jam read as a planned changeover, which would take the stop out of the downtime count | held | held |

The design already put pixels first: stops and their causes come from the belt and the stack light, so a dark or blurred clip and a cause the model gets wrong were already sent for review. Fixed: a fault code the model reads while the stack light is green in the frames now goes to a person instead of straight into the maintenance log, and a note to the reviewer in the frames does the same.
