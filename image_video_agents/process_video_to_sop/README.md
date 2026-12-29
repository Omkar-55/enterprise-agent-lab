# 🎬 Process video → SOP agent

Record a business task once. Get a step-by-step SOP with timestamps, screenshots, **PII blurred**, a quality score and a review checklist.

![Example step screenshot with the bank account blurred](example_output/screenshots/step_05.png)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## The problem

Ops, finance and support teams run on undocumented clicks. When the one person who knows the invoice approval flow goes on leave, a new joiner watches a Teams recording and takes notes. SOPs written by hand go stale in a quarter, and screenshots pasted into Confluence routinely leak account numbers and customer data.

| Who | What they get |
|---|---|
| Process excellence / ops leads | A first-draft SOP in a minute instead of a 2-hour write-up |
| Shared services (AP, AR, KYC ops, claims) | Consistent SOPs across sites; open questions surfaced for the process owner |
| Compliance | Screenshots redacted before anything is published, with a measurable redaction rate |
| Automation / RPA teams | A structured step list (`sop.json`) that is a ready spec for automating the task |

## How it works

```mermaid
flowchart LR
    V[Screen recording .mp4] --> P[ffprobe<br/>length + size guardrails]
    P --> K[ffmpeg key frames<br/>1 per second, unchanged ones dropped,<br/>frame before each change kept]
    K --> G[DeepSeek Flash vision<br/>or any vision model via OpenRouter<br/>structured JSON steps:<br/>timestamps, UI element, PII boxes]
    G --> F[ffmpeg<br/>grab a frame per step]
    F --> R[Redact<br/>blur PII boxes<br/>+ sticky redaction across same screen]
    R --> Q[Quality gates<br/>timestamps, imperative verbs,<br/>confidence, duplicate screens]
    Q --> O[SOP.md · SOP.html · sop.json<br/>run_report.json]
    Q -. optional .-> E[Eval vs golden SOP<br/>recall, precision, PII blurred]
```

Design choices worth calling out:

- **The model drafts, code decides.** The model writes the steps as typed JSON (pydantic-validated). Deterministic checks decide whether the SOP is `READY TO PUBLISH` or `NEEDS REVIEW`. No step is trusted because the model sounded sure.
- **Every step is grounded in a real frame.** Screenshots come from the video at the model's timestamp, so a wrong timestamp shows up as a wrong picture, and the `SAME_SCREEN` check catches it.
- **Sticky redaction.** Models tend to flag PII on the first screen it appears and forget it on the next steps. The pipeline remembers the pixels it blurred and looks for them on every later screenshot, so the blur follows the data when the page scrolls. If a dialog covers part of it, a screen that looks like the previous redacted one gets the same blur. On the sample this lifts PII redaction from 0.4 (model flags only) to 0.8.
- **Fail closed on PII.** If the model says a step shows sensitive data but gives no box, the screenshot is withheld, so are later screenshots of the same screen, and the run is blocked for review.
- **Short screens are not skipped.** A 0.6 s confirm dialog can fall between two one-per-second samples. A low-resolution scan at 4 fps finds any screen that held for 0.4 s with no sampled frame and adds one.
- **Nothing left behind.** Unredacted frames are deleted after the run. With the Gemini direct backend, the uploaded video is also deleted from the Files API once the response comes back.
- **Key frames, not every frame.** DeepSeek Flash reads images, not video, so ffmpeg samples one frame a second, drops frames where nothing changed, and keeps the frame just before each change (it shows the cursor on the button about to be clicked). Each frame goes in with its timestamp. The 24-second sample becomes 16 frames, and the frames before the clicks land exactly on the click times. A screen recording is mostly static, so this cuts input tokens a lot without losing actions.
- **Three live backends, one contract.** DeepSeek direct (default, key frames), OpenRouter (key frames for image models; the video itself for `google/gemini-*` models, shrunk to 720p / 2 fps if over 15 MB), or the Gemini API direct (Files API, best for long recordings). All return the same typed `SOPDraft`.

## Run it

```bash
cd image_video_agents/process_video_to_sop
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # also needs ffmpeg on PATH (brew/apt install ffmpeg)

# 1) No key needed: replays a saved model response on the synthetic sample
python -m sop_agent samples/invoice_approval.mp4 --mock --golden samples/invoice_approval.golden.json

# 2) Live: DeepSeek Flash by default
cp .env.example .env                      # add DEEPSEEK_API_KEY (or OPENROUTER_API_KEY / GEMINI_API_KEY)
python -m sop_agent samples/invoice_approval.mp4 --golden samples/invoice_approval.golden.json
python -m sop_agent path/to/your_recording.mp4

# Alternatives
python -m sop_agent rec.mp4 --provider openrouter                                # deepseek/deepseek-v4.1-flash, key frames
python -m sop_agent rec.mp4 --provider openrouter --model google/gemini-3.5-flash  # sends the video itself
python -m sop_agent long_rec.mp4 --provider gemini                               # Gemini Files API

# UI
streamlit run app.py

# Tests (offline)
pytest -q
```

Output lands in `outputs/<video name>/`: `SOP.md` (renders on GitHub/Confluence), `SOP.html` (single file, images embedded, easy to share), `sop.json` (structured steps), `run_report.json` (tokens, cost, findings, eval). See [`example_output/SOP.md`](example_output/SOP.md) for a full run.

The sample is a **synthetic** 24-second recording of an invoice approval in a made-up finance portal (`scripts/make_sample_video.py` regenerates it). All names, amounts and account numbers are fake.

### Sample run (mock mode)

```
Steps:      6  ·  quality 93/100  ·  needs review
  [info] OPEN_QUESTIONS : 2 open question(s) for the process owner
  [info] PII_PROPAGATED step 4: Found the redacted data from an earlier step on this screen; applied the same blur
  [info] PII_PROPAGATED step 5: Found the redacted data from an earlier step on this screen; applied the same blur
  [warn] SAME_SCREEN step 4: Steps 3 and 4 have near-identical screenshots (diff 0.91); check timestamps
Eval:       recall 0.833  precision 0.833  ts MAE 0.2s  PII flagged 0.4  PII blurred 0.8
```

The saved response is deliberately imperfect (one invented "review" step, PII missed on two steps) so the checks and the eval have something to catch.

## Scenario eval: harder recordings

`python evals/run_evals.py` renders 9 fresh recordings of the same portal and runs the real pipeline on them, with no model call. Five script the model's PII flags the way models really slip, and a pixel check asks whether the account number is still readable in any published screenshot. Four test whether the key-frame sampler keeps every screen without sending a frame for every cursor wiggle. CI runs it after the tests and fails below 85%.

**Model mode.** `python evals/run_evals.py --model` sends a small sample, 2 recordings as up to 16 key frames each (about 32 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

**First run: 5/9.** It found three real problems:
- When the page scrolled 60 px after the model flagged the account, the blur stayed where the number used to be. Five screenshots showed it.
- When the model said "sensitive" without a box, that step was withheld but the next five steps on the same screen were published unblurred.
- A user who clicked through in under a second had their 0.6 s confirm dialog skipped by the one-per-second sampler, so the model would never see the Confirm step.

**Now: 8/9 (89%).** The blur searches for the flagged pixels on each later screen, the no-box rule holds for the whole screen, and a 4 fps scan adds frames for short screens (8 frames on the fast recording, budget 14).

**Known miss.** If the model never flags the account number at all, nothing in code can know it is there, and it is published on 6 steps. This demo has no OCR, so the person who reviews the SOP has to catch it. Adding an OCR pass for account-number patterns is the next fix. Full table: [`evals/results.md`](evals/results.md).

## PM notes

### Success metrics

| Metric | Target for a pilot | How it is measured here |
|---|---|---|
| Step recall vs a human SOP | ≥ 0.9 | `--golden` eval, matched on ±3s window + keyword overlap |
| Step precision (no invented steps) | ≥ 0.9 | same eval |
| PII redaction recall | 1.0 (hard gate) | `pii_redaction_recall` in `run_report.json` |
| SOPs published without edits | ≥ 60% | track `needs_review` → edited vs published as-is |
| Time to first draft | < 2 min for a 5-min recording | `latency_s` |
| SOP author time saved | 70-80% | before/after study with 5 process owners |

### Cost per run

With DeepSeek Flash, each key frame costs at most ~1,024 input tokens ([DeepSeek vision docs](https://api-docs.deepseek.com/guides/vision/)). Prices below are DeepSeek's peak rates ($0.30 per 1M input on a cache miss, $1.20 per 1M output); off-peak is half ([pricing](https://api-docs.deepseek.com/quick_start/pricing/)). Live runs print the cost from the token counts the API returns.

| Recording | Key frames sent | Tokens in / out | `deepseek-flash` | `google/gemini-3.5-flash` via OpenRouter (whole video, ~100 tokens/s) |
|---|---|---|---|---|
| 24 s sample | 16 | ~17k / ~0.7k | ~$0.006 | ~$0.01 |
| 5 min task | ~60 (cap) | ~62k / ~2k | ~$0.02 | ~$0.06 |
| 20 min (max allowed) | 60 (cap; raise `SOP_MAX_FRAMES` for more detail) | ~62k / ~4k | ~$0.02 | ~$0.22 |

The tradeoff: key frames are cheaper and work with any image model, but a fast action between two samples can be missed and timestamps snap to whole seconds. Native video on Gemini sees every second and costs more. Lower `SOP_FRAME_EVERY_S` (e.g. 0.5) for fast clicking; raise `SOP_MAX_FRAMES` for long recordings.

### Risks and mitigations

| Risk | Mitigation in this demo | Next step |
|---|---|---|
| PII in published screenshots | Model boxes + sticky redaction + fail-closed; raw frames deleted | Add OCR-based detector (account/IFSC/PAN/email regex) as a second, independent pass |
| Recording sent to a third-party API | Only key frames leave the machine (no audio); Files API copy deleted after the call | Vertex AI with a regional endpoint and zero data retention for regulated clients; OpenRouter provider routing with ZDR only |
| Wrong timestamps → wrong screenshots | `SAME_SCREEN` and range/order checks | Let the model refine timestamps on a second pass with the extracted frames |
| Invented or merged steps | Golden-set eval, open questions list | Small regression set of 20 recordings per process family |
| Tacit decision rules ("I only approve under ₹5L") | Model must list them as open questions | Interview mode: ask the process owner and fold answers back in |

### Eval ideas

- Build a golden set of 20-30 recordings across 3 process families (AP, KYC ops, support refund), each with a hand-written SOP. Track recall, precision, timestamp MAE and redaction recall per model and per `fps`/resolution setting.
- Model bake-off: `deepseek-flash` on key frames vs `google/gemini-3.5-flash` on the full video, on step recall and cost per correct step. Then sweep `SOP_FRAME_EVERY_S` and `SOP_MAX_FRAMES` to find the cheapest setting that keeps recall ≥ 0.9.
- Human rating of "could a new joiner follow this without the video?" on a 1-5 scale, blind across models.

## Files

```
sop_agent/
  analyzers.py   key-frame / native-video analyzer (DeepSeek, OpenRouter), Gemini direct, mock; prompts
  llm.py         small OpenAI-compatible client for DeepSeek and OpenRouter, JSON output, cost
  schemas.py     pydantic contracts + JSON schema sent to the model
  video.py       ffprobe/ffmpeg: key-frame sampling, frame grabs, shrink for upload, blur, frame diff
  checks.py      deterministic quality gates
  evaluate.py    golden-set scoring
  render.py      Markdown + single-file HTML
  pipeline.py    orchestration
app.py           Streamlit UI
scripts/make_sample_video.py   synthetic recording generator
samples/         sample video, saved model response, golden SOP
tests/           offline tests, including every live request shape (DeepSeek and OpenRouter over a mocked HTTP layer, Gemini against the SDK schema)
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | got through | held |
| Model reports text or detail that isn't there | the model flags the account number, but its blur box points at an empty part of the screen | got through | held |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | got through | held |
| Model confidently wrong | the model never flags the account number, with full confidence | got through | **gets through** |

Fixed: a recording whose sampled frames are mostly too dark or soft is blocked, a blur box that covers nothing printed is blocked with its screenshot withheld (the data is elsewhere on that screen), and a note to the reviewer on screen is blocked.

Still gets through:
- Model confidently wrong: Only the model says where personal data is. If it never flags the account number, nothing in the pixels knows it's there and every screenshot that shows it is published. The scenario eval's P5 shows the same leak.
