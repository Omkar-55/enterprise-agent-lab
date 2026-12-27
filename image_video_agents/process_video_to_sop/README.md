# 🎬 Process video → SOP agent

Record a business task once. Get a step-by-step SOP with timestamps, screenshots, **PII blurred**, a quality score and a review checklist.

![Example step screenshot with the bank account blurred](example_output/screenshots/step_05.png)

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
    P --> G[Gemini video understanding<br/>via OpenRouter or Gemini API<br/>structured JSON steps:<br/>timestamps, UI element, PII boxes]
    G --> F[ffmpeg<br/>grab a frame per step]
    F --> R[Redact<br/>blur PII boxes<br/>+ sticky redaction across same screen]
    R --> Q[Quality gates<br/>timestamps, imperative verbs,<br/>confidence, duplicate screens]
    Q --> O[SOP.md · SOP.html · sop.json<br/>run_report.json]
    Q -. optional .-> E[Eval vs golden SOP<br/>recall, precision, PII blurred]
```

Design choices worth calling out:

- **The model drafts, code decides.** Gemini writes the steps as typed JSON (pydantic-validated). Deterministic checks decide whether the SOP is `READY TO PUBLISH` or `NEEDS REVIEW`. No step is trusted because the model sounded sure.
- **Every step is grounded in a real frame.** Screenshots come from the video at the model's timestamp, so a wrong timestamp shows up as a wrong picture, and the `SAME_SCREEN` check catches it.
- **Sticky redaction.** Models tend to flag PII on the first screen it appears and forget it on the next steps of the same screen. If a screenshot looks like the previous redacted one, the same blur is applied. On the sample this lifts PII redaction from 0.4 (model flags only) to 0.8.
- **Fail closed on PII.** If the model says a step shows sensitive data but gives no box, the screenshot is withheld and the run is blocked for review.
- **Nothing left behind.** Unredacted frames are deleted after the run. With the Gemini direct backend, the uploaded video is also deleted from the Files API once the response comes back.
- **Shrink before sending.** Recordings over 15 MB are re-encoded to 720p at 2 fps with no audio before upload. Screen recordings barely change between frames, so UI text stays readable at a fraction of the size.
- **Two live backends, one contract.** OpenRouter (default, one key for many models, video sent inline) or the Gemini API direct (Files API, better for long recordings). Both return the same typed `SOPDraft`.

## Run it

```bash
cd image_video_agents/process_video_to_sop
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # also needs ffmpeg on PATH (brew/apt install ffmpeg)

# 1) No key needed: replays a saved model response on the synthetic sample
python -m sop_agent samples/invoice_approval.mp4 --mock --golden samples/invoice_approval.golden.json

# 2) Live: OpenRouter by default, or Gemini direct
cp .env.example .env                      # add OPENROUTER_API_KEY (or GEMINI_API_KEY)
python -m sop_agent samples/invoice_approval.mp4 --golden samples/invoice_approval.golden.json
python -m sop_agent path/to/your_recording.mp4 --model google/gemini-3.5-flash-lite   # cheaper
python -m sop_agent path/to/long_recording.mp4 --provider gemini                       # Files API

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
  [info] PII_PROPAGATED step 4: Screen looks like the previous redacted one; applied the same blur
  [info] PII_PROPAGATED step 5: Screen looks like the previous redacted one; applied the same blur
  [warn] SAME_SCREEN step 4: Steps 3 and 4 have near-identical screenshots (diff 0.83); check timestamps
Eval:       recall 0.833  precision 0.833  ts MAE 0.2s  PII flagged 0.4  PII blurred 0.8
```

The saved response is deliberately imperfect (one invented "review" step, PII missed on two steps) so the checks and the eval have something to catch.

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

Gemini samples video at about 1 frame per second; at low media resolution that is about 100 tokens per second of video ([Gemini video docs](https://ai.google.dev/gemini-api/docs/video-understanding)). Live runs report the real cost that OpenRouter returns.

| Recording | Tokens in / out | `google/gemini-3.5-flash` ($1.50 / $9 per 1M) | `google/gemini-3.5-flash-lite` ($0.30 / $2.50) |
|---|---|---|---|
| 24 s sample | ~3k / ~0.7k | ~$0.01 | ~$0.003 |
| 5 min task | ~30k / ~2k | ~$0.06 | ~$0.014 |
| 20 min (max allowed) | ~120k / ~4k | ~$0.22 | ~$0.05 |

Prices from [OpenRouter](https://openrouter.ai/compare/google/gemini-3.5-flash/google/gemini-3.5-flash-lite) and the [Gemini pricing page](https://ai.google.dev/gemini-api/docs/pricing) in Dec 2026; check before quoting. With the Gemini direct backend, `SOP_FPS=0.5` halves video tokens for slow walkthroughs and `SOP_MEDIA_RESOLUTION=high` triples them but reads small UI text better.

### Risks and mitigations

| Risk | Mitigation in this demo | Next step |
|---|---|---|
| PII in published screenshots | Model boxes + sticky redaction + fail-closed; raw frames deleted | Add OCR-based detector (account/IFSC/PAN/email regex) as a second, independent pass |
| Recording sent to a third-party API | Shrunk, audio stripped; Files API copy deleted after the call | Vertex AI with a regional endpoint and zero data retention for regulated clients; OpenRouter provider routing with ZDR only |
| Wrong timestamps → wrong screenshots | `SAME_SCREEN` and range/order checks | Let the model refine timestamps on a second pass with the extracted frames |
| Invented or merged steps | Golden-set eval, open questions list | Small regression set of 20 recordings per process family |
| Tacit decision rules ("I only approve under ₹5L") | Model must list them as open questions | Interview mode: ask the process owner and fold answers back in |

### Eval ideas

- Build a golden set of 20-30 recordings across 3 process families (AP, KYC ops, support refund), each with a hand-written SOP. Track recall, precision, timestamp MAE and redaction recall per model and per `fps`/resolution setting.
- Model bake-off on OpenRouter: `google/gemini-3.5-flash` vs `google/gemini-3.5-flash-lite` vs other video-capable models, on cost per correct step.
- Human rating of "could a new joiner follow this without the video?" on a 1-5 scale, blind across models.

## Files

```
sop_agent/
  analyzers.py   OpenRouter (default), Gemini direct (Interactions API) and mock analyzers, prompts
  openrouter.py  minimal OpenAI-compatible client with strict JSON schema output
  schemas.py     pydantic contracts + JSON schema sent to the model
  video.py       ffprobe/ffmpeg frame grabs, shrink for upload, blur, frame diff
  checks.py      deterministic quality gates
  evaluate.py    golden-set scoring
  render.py      Markdown + single-file HTML
  pipeline.py    orchestration
app.py           Streamlit UI
scripts/make_sample_video.py   synthetic recording generator
samples/         sample video, saved model response, golden SOP
tests/           offline tests, including both live request shapes (OpenRouter over a mocked HTTP layer, Gemini against the SDK schema)
```
