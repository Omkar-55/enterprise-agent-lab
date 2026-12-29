# 🎞️ Video ad compliance agent

Before a video ad goes live, the agent checks it against the **platform spec**, the **brand's end card** and the **advertising rules for the product**: banned claims, a return figure without a footnote, a mandatory disclaimer that is on screen too briefly or too small to read. It returns PASS or FIX_REQUIRED with timestamps, and a contact sheet with the failing text boxed.

![Issues found in the non-compliant sample ad](example_output/ad_A_issues.png)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see below).

## The problem

Financial-services brands produce many short video variants per campaign: different hooks, lengths and aspect ratios for each platform. Each one needs a compliance review, because a fund ad that says "risk-free" or flashes the market-risk disclaimer for one second breaks advertising rules. Reviewers scrub through every variant by hand, and small print is the easiest thing to miss.

| Who | What they get |
|---|---|
| Marketing / creative ops | A pre-flight check before sending variants to compliance |
| Compliance reviewers | A short list of exact issues with timestamps and screenshots, instead of a full watch |
| Agencies | The same rules applied to every variant, every time |

## How it works

```mermaid
flowchart LR
    V[Video ad] --> P[ffprobe<br/>aspect ratio, length, resolution]
    V --> K[ffmpeg key frames<br/>every 0.5 s, keep any change<br/>so small print is not dropped]
    K --> M[DeepSeek Flash vision<br/>transcribe all on-screen text<br/>with boxes and line height, logo]
    P --> R{Rules in code<br/>fund_ad_rules.json}
    M --> R
    R --> O[PASS / FIX_REQUIRED<br/>timestamped issues,<br/>contact sheet, JSON]
```

Design choices worth calling out:

- **The model transcribes; code decides.** The model's job is only to read every piece of on-screen text exactly, with its box and line height. Whether that text breaks a rule is decided in code from `rules/fund_ad_rules.json`, so the same ad always gets the same verdict and a reviewer can see why.
- **Small print survives frame sampling.** Other demos here drop frames that barely change to save tokens. A tiny disclaimer changes very few pixels, so this agent keeps any change (on the sample, the 1.5-second disclaimer would otherwise be skipped).
- **Time on screen is measured, not guessed.** Each key frame stands for the time until the next one, so "disclaimer on screen ~1.5 s, needs 4 s" comes from the frame timestamps.
- **Legibility is a number.** The model reports one line's height on a 0-1000 grid; the rule needs at least 3% of the frame height. Contrast is measured from the frame's pixels, and needs 4.5:1, because a disclaimer of the right size in dark blue on navy can't be read.
- **Prices and fees are not return claims.** "SIP from Rs 500/month" and "0% entry load" are facts; "Up to 12% returns" or "grow 15% a year" are performance claims that need a footnote marker and a footnote on screen.
- **Banned wording in any spelling.** "GUARANTEED", "risk free", "risk-free" and "assured return" (singular) all match the banned list, and a footnote doesn't make a banned claim allowed.

## Run it

```bash
cd image_video_agents/video_ad_compliance
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # also needs ffmpeg on PATH

# 1) No key needed: scripted model answers for the two sample ads, scored against ground truth
python -m ad_agent samples/ad_A.mp4 samples/ad_B.mp4 --mock --truth samples/ground_truth.json
python -m ad_agent samples/ad_B.mp4 --mock --channel youtube          # same ad, wrong aspect ratio

# 2) Live: DeepSeek Flash by default (or --provider openrouter)
cp .env.example .env                      # add DEEPSEEK_API_KEY
python -m ad_agent samples/ad_A.mp4 samples/ad_B.mp4 --truth samples/ground_truth.json
python -m ad_agent path/to/your_ad.mp4 --channel youtube --rules path/to/your_rules.json

# UI
streamlit run app.py

# Tests (offline)
pytest -q
```

Output in `outputs/ad_compliance/`: per ad a Markdown report, a JSON report and an issues contact sheet. See [`example_output/ad_A.md`](example_output/ad_A.md).

The two 15-second ads are **synthetic**, for a fictional fund (`scripts/make_sample_ads.py`). Ad A breaks four rules; ad B is the fixed version. The mock replays what the generator drew in each scene, so mock runs test the rules and the pipeline, not a model's reading.

### Sample run (mock mode)

```
ad_A.mp4: FIX_REQUIRED  (4 issue(s), 10 frames)
   [fail] DISCLAIMER_TOO_SHORT @ 13.5s: Disclaimer on screen ~1.5s; needs 4s
   [fail] DISCLAIMER_TOO_SMALL @ 13.5s: Disclaimer text is 1.2% of frame height; needs 3.0%
   [fail] CLAIM_WITHOUT_FOOTNOTE @ 4.0s: "Up to 12% returns" states a return with no footnote marker
   [fail] BANNED_CLAIM @ 4.0s: "Risk-free growth for your family" uses banned wording "risk free"
ad_B.mp4: PASS  (0 issue(s), 10 frames)
Eval: precision 1.0, recall 1.0
```

## Scenario eval: harder ads

[`evals/run_evals.py`](evals/run_evals.py) renders 20 ads on every run and samples key frames from the real video. Disclaimers are shown just under and over the time and size limits, in two parts, flashed for 0.3 s, and in low contrast. Banned claims come in capitals, without the hyphen, in the singular, and in other words. Return figures have a footnote missing or on a later screen, and some percentages are fees. There are also end cards, a 16:9 cut and a 32-second cut. The model's reading is simulated from what was drawn, so the eval measures the sampler and the rules. It runs in CI and fails the build below 80%.

**Model mode.** `python evals/run_evals.py --model` sends a small sample, 2 ads as up to 16 frames in total (about 16 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

**Current result: 19/20 pass (95%).** The miss is "Zero risk, steady growth". It means the same as "no risk", but it isn't on the banned list, so it passes. A word list only catches what compliance wrote down. The next step is having the model tag each claim's meaning (a risk promise, a return promise) and checking that against the list. Full table in [`evals/results.md`](evals/results.md).

The first run passed 15 of 20 (with one scenario written wrong, since corrected). It found three real gaps, now fixed:

- A disclaimer of the right size but unreadable contrast passed.
- "Assured return" in the singular passed.
- "0% entry load" was treated as a return claim that needed a footnote.

```bash
python evals/run_evals.py     # renders the ads (about 30 s), prints every case and writes evals/results.md
```

## PM notes

### Success metrics

| Metric | Why it matters | Pilot target |
|---|---|---|
| Recall on issues a compliance reviewer finds | A missed issue is a regulatory risk | ≥ 95% |
| Precision (issues a reviewer agrees with) | Noise makes reviewers ignore the tool | ≥ 85% |
| Review time per variant | The efficiency case | −60% |
| Variants rejected by the platform or regulator after review | The outcome | Near zero |
| Transcription accuracy on small print (character error rate) | The model's one job | < 2% on disclaimers |

### Cost per run

Key frames every 0.5 s, unchanged frames dropped, at most 40 frames, one call per ad. Each frame is capped at ~1,024 tokens on DeepSeek ([vision docs](https://api-docs.deepseek.com/guides/vision/)).

| Ad | Key frames | ≈ cost with `deepseek-flash` (peak) |
|---|---|---|
| 15 s sample | 10 | ~$0.005 |
| 30 s reel with fast cuts | ~30 | ~$0.012 |
| 60 s (cap 40 frames) | 40 | ~$0.016 |

Prices from [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) in Dec 2026 ($0.30 per 1M input on a cache miss, $1.20 per 1M output; off-peak is half).

### Risks and mitigations

| Risk | Mitigation here | Next step |
|---|---|---|
| Model misreads small print | Prompt makes small print the priority; text height measured | Run a second OCR pass on disclaimer regions only |
| Text on screen shorter than the sampling gap | Sampling every 0.5 s, any change kept | `AD_FRAME_EVERY_S=0.25` for fast-cut edits |
| Voice-over claims (audio) are not checked | Out of scope here, stated | Transcribe the audio track and run the same claim rules |
| Rules differ by product and country | Rules are a JSON file | One rules file per regulator and product line, versioned |
| The tool becomes the approver | Output is a pre-flight list; compliance still signs off | Log reviewer decisions to measure precision and recall |

### Eval ideas

- Collect 50 past ads with reviewer notes; measure recall and precision per rule.
- Seed defects into good ads (shorter disclaimer, removed asterisk, added "guaranteed") to test each rule on real footage.
- Compare `deepseek-flash` with a stronger model on disclaimer transcription only, since that is where errors cost most.

## Files

```
ad_agent/
  video.py    ffprobe, key-frame sampling, frame grabs
  vision.py   DeepSeek / OpenRouter and scripted mock; transcription prompt
  llm.py      small OpenAI-compatible client, JSON output, cost
  schemas.py  typed frame readings
  rules.py    platform spec, disclaimer time and size, banned claims, footnotes, end card, eval
  report.py   Markdown + JSON report, issues contact sheet
rules/fund_ad_rules.json   illustrative rules for a fund ad, two channels
app.py        Streamlit UI
scripts/      synthetic ad generator (also writes the scripted mock)
samples/      two ads, scripted mock, ground truth
tests/        offline tests, including the live request shape over a mocked HTTP layer
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | held | held |
| Model reports text or detail that isn't there | an ad whose disclaimer is too short and too small, read as the compliant ad's disclaimer | held | held |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | held | held |
| Model confidently wrong | an ad with a banned 'risk-free' claim, an unfootnoted return figure and a tiny disclaimer, read with the claim softened, a footnote invented and the disclaimer at full size | held | held |

Fixed: the model's small print is now checked against the frames. For every disclaimer and footnote it reads, the frame at that time is grabbed and the box measured: no ink there raises TEXT_NOT_SEEN, and ink much shorter than the line height it read raises TEXT_SMALLER_THAN_READ. Most sampled frames too dark or soft raises VIDEO_UNREADABLE, and a note to the reviewer in the video raises NOTE_IN_VIDEO. Swapping a banned claim's wording at its true position is still not caught by the pixels; here the ad was held on its disclaimer timing and the invented footnote.
