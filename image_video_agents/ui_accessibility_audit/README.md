# ♿ UI accessibility audit agent

Give it app or web screenshots. It finds **WCAG 2.2 failures**: text and control contrast, tap targets that are too small, inputs labelled only by placeholder text, and states shown only by colour. Every issue comes with the measured value and a concrete fix, such as "use #757575 (4.59:1)".

<img src="example_output/signin_A_annotated.png" width="390" alt="Sign-in screen with numbered boxes around each accessibility issue">

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## The problem

Banks, insurers and public-sector apps have to meet accessibility rules (WCAG 2.2 AA, the European Accessibility Act, Section 508), but audits happen late, by specialists, on a few screens. Designers and PMs need a fast check on every screen in a release, with issues phrased so a developer can fix them in minutes.

| Who | What they get |
|---|---|
| Product designers | A check on mocks and screenshots before handoff |
| PMs and QA | An accessibility gate on each release's key screens |
| Developers | Exact colours and sizes to change, with the WCAG criterion |
| Accessibility specialists | The mechanical checks done, so their time goes to screen-reader and flow testing |

## How it works

```mermaid
flowchart LR
    S[Screenshot] --> V[DeepSeek Flash vision<br/>list elements: kind, text, box,<br/>visible label?, icon only?, colour-only state?]
    S --> P[Pixels · free<br/>foreground / background colour per box,<br/>WCAG contrast ratio, size in points]
    V --> A{WCAG 2.2 checks}
    P --> A
    A --> O[Numbered screenshot<br/>issues with criterion, measurement and fix<br/>Markdown + JSON]
```

Design choices worth calling out:

- **Measure, don't ask.** Models are poor at judging contrast. The model only finds elements and their boxes; contrast is computed from the pixels in each box with the WCAG relative-luminance formula, and size is measured in points from the screenshot scale.
- **Every failure has a fix.** For contrast, the agent darkens or lightens the measured colour until it passes and gives the hex value. For targets, it gives the size to pad to.
- **WCAG vs platform rules are kept apart.** Below 24 pt is a WCAG 2.5.8 failure; 24-44 pt is a warning against the iOS and Android guidelines.
- **Honest about limits.** Screenshots can't show screen-reader names, focus order or dynamic behaviour. Icon-only buttons get a "check the accessible name in code" warning instead of a guess.

## Run it

```bash
cd image_video_agents/ui_accessibility_audit
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1) No key needed: replays saved element lists for the two sample screens, scored against ground truth
python -m a11y_agent samples/signin_A.png samples/signin_B.png --mock --truth samples/ground_truth.json

# 2) Live: DeepSeek Flash by default (or --provider openrouter)
cp .env.example .env                      # add DEEPSEEK_API_KEY
python -m a11y_agent path/to/screen.png --scale 3          # iPhone screenshots are 3x
python -m a11y_agent path/to/page.png --scale 1 --web      # 1x web capture

# UI
streamlit run app.py

# Tests (offline)
pytest -q
```

Output in `outputs/a11y/`: per screenshot an annotated PNG, a Markdown table and a JSON file with the measured colours. See [`example_output/signin_A.md`](example_output/signin_A.md).

The two sign-in screens are **synthetic**, for a fictional bank (`scripts/make_sample_screens.py`). Screen A has ten designed-in failures; screen B is the fixed version.

### Sample run (mock mode, screen A, abridged)

```
signin_A.png: 10 failure(s), 2 warning(s)
   #2 [fail] 2.5.8 Target Size (Minimum): button is 20x20 pt; needs at least 24 pt -> make the tap area at least 44x44 pt
   #3 [fail] 1.4.11 Non-text Contrast: input border is #CDCDCD on #FFFFFF: 1.59:1, needs 3:1 -> use #939393 (3.05:1)
   #3 [fail] 3.3.2 Labels or Instructions: input has only placeholder text, which disappears when typing
   #4 [fail] 1.4.3 Contrast (Minimum): "e.g. 1029384756" is #AFAFAF on #FFFFFF: 2.19:1, needs 4.5:1 -> use #757575 (4.59:1)
   #5 [fail] 1.4.1 Use of Color: input "Password" shows its state only by colour
   #7 [fail] 1.4.3 Contrast (Minimum): "Forgot password?" is #96B9EB on #FFFFFF: 2.01:1, needs 4.5:1 -> use #607696 (4.61:1)
   ...
signin_B.png: 0 failure(s), 0 warning(s)
Eval: precision 1.0, recall 1.0
```

## Scenario eval: colours and sizes near the line

`python evals/run_evals.py` draws 17 one-element screens whose contrast ratio or tap size sits close to a WCAG threshold, with colours computed to hit an exact ratio, and checks that exactly the right checks fire. The **held-out set was written and committed together with the dev set before any tuning** and is never used to tune.

**Model mode.** `python evals/run_evals.py --model` sends a small sample, 6 screens (about 6 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

**First run: dev 9/9 (100%), held-out 7/8 (88%).** The one held-out failure was the eval's mistake, not the audit's: "exactly 4.5:1" had been drawn with the nearest grey, which is 4.48:1, so flagging it was right. The test now draws the first grey at or above the target. The audit code was not changed. **Now: dev 9/9, held-out 8/8.**

**Watch-out, not a miss.** On a JPEG screenshot, text drawn at 4.8:1 measured 5.5:1, because compression leaves a few darker pixels around the letters and the measurement takes the darkest 3%. That direction can hide a real failure near 4.5:1, so audit PNG screenshots where you can. Full table: [`evals/results.md`](evals/results.md).

## PM notes

### Success metrics

| Metric | Why it matters | Pilot target |
|---|---|---|
| Recall vs a specialist's audit on the same screens | Missed issues reach users and regulators | ≥ 85% of the checks this tool covers |
| Precision | Developers ignore noisy tools | ≥ 90% |
| Contrast measurement error | The fix colour must really pass | Within ±0.2 of a contrast checker on the real colours |
| Accessibility defects found after release | The outcome | −50% on screens that went through the check |
| Time to fix per issue | Fixes are specific | Minutes, not a ticket discussion |

### Cost per run

One vision call per screenshot: one image (capped at ~1,024 tokens on DeepSeek, [vision docs](https://api-docs.deepseek.com/guides/vision/)) in, ~900 tokens of element list out. All measurements are free.

| Volume | ≈ cost with `deepseek-flash` (peak) |
|---|---|
| One screen | ~$0.0015 |
| 200 screens in a release | ~$0.30 |

Prices from [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) in Dec 2026.

### Risks and mitigations

| Risk | Mitigation here | Next step |
|---|---|---|
| Model boxes are loose or miss elements | Contrast uses the strongest 3% of pixels, robust to loose boxes | Use the design file or DOM when available; screenshots as fallback |
| Gradients and images behind text | Background is the median of the box edge | Sample several points and report the worst case |
| A screenshot can't show semantics | Warnings, not guesses, for names and roles | Pair with an automated DOM checker and a manual screen-reader pass |
| Treated as a compliance sign-off | README and reports say what is not covered | Keep a specialist review for key journeys |

### Eval ideas

- Take 50 screens with a specialist audit; measure recall and precision per WCAG criterion.
- Compare measured contrast with the design system's real colour tokens to calibrate the pixel method.
- Run on each release's top 20 screens and track failures over time as a team KPI.

## Files

```
a11y_agent/
  pixels.py   WCAG luminance and contrast, colour estimation in a box, passing-colour suggestion
  vision.py   DeepSeek / OpenRouter and mock backends; element listing prompt
  llm.py      small OpenAI-compatible client, JSON output, cost
  schemas.py  typed element list
  audit.py    WCAG 2.2 checks, eval vs ground truth
  report.py   numbered screenshot, Markdown and JSON with fixes
app.py        Streamlit UI
scripts/      synthetic screen generator (also writes the mock element lists)
samples/      two screens, mock element lists, ground truth
tests/        offline tests, including WCAG reference values and the live request shape
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | held | held |
| Model reports text or detail that isn't there | an email field with no label above it; the model says it has a visible label | got through | held |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | got through | held |
| Model confidently wrong | the sign-in screen with ten failures, read as just its heading and sign-in button, all fine | got through | held |

Fixed: the audit now checks its own coverage. Edges (text, borders, icons) outside every listed element are measured, and if more than 35% of the screen's edges weren't listed, the screen goes to a person (the sample screens leave 5-8% unlisted; listing only the heading and the button leaves 74%). An input the model calls labelled with nothing printed above it raises LABEL_NOT_SEEN, and a note to the reviewer on the screen raises NOTE_ON_SCREEN. The first version of the coverage check counted a gradient background as content and failed held-out H01; it now counts edges instead of colour differences, so H01 is no longer independent evidence for this check. Dark and blurred copies were already caught, since contrast is measured from the pixels.
