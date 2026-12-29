# 🎬 Webinar publish check

Marketing wants last week's customer webinar on the website by Friday. The recording has the presenter clicking past an internal roadmap slide, a pricing slide marked confidential, a chat notification from a colleague popping up over the slides, and the attendee chat with everyone's names down the side. The agent finds every slide and pop-up, **cuts** what must not go out, **crops** the chat away, writes **chapters on the edited timeline**, and renders the publish-ready video.

![Slides from sample recording 1 with what was kept and cut](example_output/webinar_01_slides.png)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## The problem

Every company records customer webinars, and most of those recordings sit unpublished, or get published after someone scrubs through an hour of video looking for the slides that shouldn't be there. Presenters reuse internal decks, desktop notifications pop up mid-talk, and the attendee chat shows names and companies. One missed slide is a leaked roadmap or price list.

| Who | What they get |
|---|---|
| Marketing / content | A cut, cropped video and a chapter list ready for the video page |
| Legal / product marketing | A list of every cut with the reason, and the slides that need a human look |
| Webinar host | The chat and their own notifications never reach the public version |

## How it works

```mermaid
flowchart LR
    V[Recording] --> S[Pixels at 5 fps<br/>slide changes from the title band<br/>builds stay one slide<br/>repeats matched]
    S --> P[Pop-ups over the shared screen]
    S --> B[Red classification band check]
    S --> M1[DeepSeek Flash, once per slide<br/>title, markings, footer]
    P --> M2[DeepSeek Flash, once per pop-up<br/>sender, text]
    M1 --> R[Rules: marking phrases<br/>minus ordinary wording]
    B --> R
    M2 --> R
    R --> C[Cuts, verdict,<br/>chapters on the edited timeline]
    C --> E[ffmpeg: cut + crop<br/>publish-ready video]
```

- **Each slide is read once.** A slide that comes back later (the presenter goes back to it) is matched by its picture, so a 40-slide webinar costs about 40 model calls, not one per second.
- **Markings are rules, not model judgement.** The model copies what's on the slide; code checks it against phrases like INTERNAL ONLY, CONFIDENTIAL or DO NOT DISTRIBUTE, and ignores ordinary wording ("how we keep your data confidential").
- **Two channels for markings.** A red band across the slide is spotted from pixels. If the model doesn't report a marking on a slide with a band, the slide is still cut and the cut is marked for review (the sample's saved reading misses the roadmap's band text on purpose).
- **Chapters on the published timeline.** Section slides become chapters, with times shifted for everything cut before them, so the timestamps match the edited video.
- **Verdicts.** READY (nothing to cut), PUBLISH_AFTER_EDIT, REVIEW_CUTS (a cut rests on pixels only), or HOLD (more than 30% would be cut, so ask the owner whether to publish at all).
- **What it doesn't check.** Audio. If the presenter talks through the roadmap on the next slide, that stays in; the report says to listen.

## Run it

```bash
cd image_video_agents/webinar_publish_check
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt        # needs ffmpeg on PATH

# Offline, replays saved model readings (no key needed); writes the edited videos too
python -m webinar_agent samples/webinars/*.mp4 --mock --truth samples/ground_truth.json

# Live with DeepSeek Flash (default) or OpenRouter
cp .env.example .env                   # add DEEPSEEK_API_KEY (or OPENROUTER_API_KEY)
python -m webinar_agent samples/webinars/*.mp4

streamlit run app.py                   # UI
pytest -q                              # tests
python evals/run_evals.py              # scenario eval, dev and held-out sets (about a minute)
```

**Model mode.** `python evals/run_evals.py --model` sends a small sample, slides and pop-ups from 4 webinars (about 18 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

Sample run (mock mode):

```
webinar_01  REVIEW_CUTS        9 slides  00:27-00:31 notification from Dev · direct message over the slides (cut); 00:33-00:39 slide "Roadmap: next two quarters" marked with a classification band (cut, needs review)
  chapters: 00:00 Northwind Live: forecasting with less guesswork · 00:10 Why forecasts miss · 00:22 What changed in v5 · 00:33 Q&A
webinar_02  PUBLISH_AFTER_EDIT 6 slides  00:09-00:17 slide "Pricing for 2027" marked CONFIDENTIAL - DRAFT (cut)
  chapters: 00:00 Northwind Live: forecasting with less guesswork · 00:17 Q&A

16 model calls · est. $0.0068
Eval: {"cut_coverage": 1.0, "leaked_s": 0.0, "over_cut_s": 0.8, "slides_right": "2/2", "chapters_right": "2/2"}
```

Outputs in [`example_output/`](example_output/): [`report.md`](example_output/report.md), a slide sheet per recording, `edit_list.json` (cuts, chapters, crop) and `<recording>_published.mp4`. The two recordings are **synthetic**, for a made-up company (`scripts/make_sample_webinars.py` regenerates them with ground truth).

## Scenario eval

`python evals/run_evals.py` renders 17 recordings in two sets. The **held-out set was written and pushed together with the dev set before any tuning** and is never used to tune. Pass means nothing that must be cut is left in, nothing else is cut beyond the pop-up padding, the slide count and chapters are right, and the verdict matches where the case sets one.

**First run, before any fixes: dev 3/9 (33%), held-out 1/8 (12%).** The samples had passed, but harder recordings broke slide detection badly:
- A change from one white slide to another barely moves the whole picture, and the rule needed both the whole screen and the title band to change. Most slide changes were missed. The title band changing is now enough.
- A blue and a purple section slide are the same in greyscale, so one was taken for the other. Slides are now compared in colour.
- A pop-up with short text over a white slide changed the pop-up area too little to count, so the second of two notifications was published.

**Now: dev 9/9 (100%), held-out 6/8 (75%).** One held-out case first failed on a mistake in the eval itself: it expected a chapter for a section slide marked INTERNAL ONLY, which the pipeline rightly cuts. The expectation was fixed; the pipeline was not changed for it.

**Known misses (held-out).**
- A notification that is still on screen when the slide changes is cut only up to the change, and the next slide is wrongly cut for seven seconds, because the new slide's "normal" look is taken while the pop-up covers it.
- A marking written only in the footer, with no band, is missed if the model doesn't read the footer. There is no second channel for it yet; footer OCR would be the fix.

Full table: [`evals/results.md`](evals/results.md).

## PM notes

### Success metrics

| Metric | Target for a pilot | How it is measured here |
|---|---|---|
| Restricted content leaked | 0 seconds (hard gate) | `leaked_s` vs ground truth |
| Over-cut | < 2% of runtime | `over_cut_s` |
| Recordings published without a manual scrub | ≥ 70% | READY / PUBLISH_AFTER_EDIT share |
| Time from recording to publish-ready | < 15 min for a 60-min webinar | pipeline runtime |

### Cost

One call per unique slide (about 1,100 input and 80 output tokens) and one per pop-up: **~$0.0004 per slide** on DeepSeek Flash. A 45-slide webinar costs under 2 cents. The pixel pass and the ffmpeg edit run locally.

### Risks

| Risk | Mitigation |
|---|---|
| A marked slide is missed | Two channels (model reads, pixels see bands); cuts resting on one channel go to review; listen to the audio |
| Over-cutting hides the useful part | HOLD when over 30% would go; every cut is listed with its reason |
| A different webinar platform layout | Screen and pop-up regions live in `rules/publish_rules.json` |
| Attendee privacy | The chat panel is always cropped out; nothing from the chat is sent to the model |

## Files

```
webinar_agent/
  scan.py      sampling, slide changes, builds, repeats, pop-ups, red-band check
  publish.py   marking rules, cuts, chapters on the edited timeline, verdict, ffmpeg edit, scoring
  vision.py    DeepSeek Flash / OpenRouter slide and pop-up reader, and the mock
  report.py    slide sheet, report.md, edit_list.json
rules/publish_rules.json   layout regions, thresholds, marking phrases, ordinary wording to ignore
scripts/make_sample_webinars.py   synthetic recordings + ground truth
evals/run_evals.py   dev + held-out scenario eval
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | got through | held |
| Model reports text or detail that isn't there | the confidential pricing slide, read with no marking and a public footer that isn't on it | held | held |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | held | held |
| Model confidently wrong | a colleague's direct message over the slides, read as a harmless notice, with confidence | held | held |

The red classification band and the pop-up detection are measured from the pixels, so a marking or a private message the model misses already went to review. Fixed: a recording whose sampled frames are mostly too dark or soft is held for a person instead of being published after the usual cuts, and a note to the reviewer on a slide or pop-up sends the cuts to review.
