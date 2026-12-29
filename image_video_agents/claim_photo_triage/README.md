# 🚗 Claim photo triage agent

A motor insurer receives claim photos from customers. The agent checks every photo for **reuse, a capture date before the incident, editing and poor quality**, reads the visible damage, prices it against the repair tariff, and routes each claim: **fast-track**, **adjuster review** or **special investigations (SIU)**. It never denies a claim; it decides who looks next and why.

![Six sample claims and where the agent routed them](example_output/contact_sheet.png)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## The problem

Most motor claims are small and honest, yet each one waits in the same queue for an adjuster. Meanwhile a few claims reuse a photo from someone else's claim, use a photo taken before the policy incident, or claim parts that are not damaged. Claims teams want the honest small claims paid in hours and the suspicious ones in front of an investigator, with the evidence.

| Who | What they get |
|---|---|
| Claims operations | Small, clean claims fast-tracked with the reason written down |
| Adjusters | A short note per claim: what was claimed, what the photos show, the tariff estimate, what does not add up |
| Special investigations (SIU) | Only claims with a concrete fraud signal, with the evidence attached |
| Customers | Faster payouts, and a clear ask for better photos instead of a silent delay |

## How it works

```mermaid
flowchart LR
    C[Claims CSV + photos] --> F[Photo forensics · free<br/>reuse via perceptual hash,<br/>EXIF date vs incident,<br/>editing software, dark / blurred]
    C --> V[DeepSeek Flash vision<br/>damaged parts + severity,<br/>vehicle colour, photo of a screen]
    V --> E[Tariff estimate<br/>part × severity]
    F --> R{Route}
    V --> R
    E --> R
    R -->|fraud signal| S[SIU_REFERRAL]
    R -->|something does not add up| A[ADJUSTER_REVIEW]
    R -->|clean, small, consistent| T[FAST_TRACK]
```

Design choices worth calling out:

- **Fraud signals come from code, not the model.** Photo reuse (difference hashes of the photo, its centre crops, its mirror image and small rotations back, after trimming a black or white screenshot frame, so a copy survives resizing, recompression, cropping, mirroring and being screenshotted on a phone), a camera date before the incident, and editing software in the file metadata are measured deterministically. They are explainable to an investigator and to a regulator. The model is asked only what pixels can't answer: which parts are damaged and how badly.
- **The model never sets the price.** It names parts and severity; the estimate comes from the insurer's tariff table (`rules/repair_costs.json`). A claim far above the tariff goes to an adjuster.
- **Reuse protects the earlier customer.** When a photo appears on two claims, the later claim goes to SIU; the earlier one gets only a note, since that customer may be the victim of the copy.
- **Ask, don't reject.** An unusable photo routes to an adjuster with a specific ask for the customer ("daylight photos of each damaged part"), not a denial.
- **No automated denials.** Every route is "who looks next". Decisions that affect the customer stay with people, which is also what insurance regulators expect.

## Run it

```bash
cd image_video_agents/claim_photo_triage
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1) No key needed: replays saved model assessments, scored against the correct routes
python -m claim_agent samples/claims.csv --photos samples/photos --mock --truth samples/ground_truth.json

# 2) Live: DeepSeek Flash by default (or --provider openrouter)
cp .env.example .env                      # add DEEPSEEK_API_KEY
python -m claim_agent samples/claims.csv --photos samples/photos --truth samples/ground_truth.json

# UI
streamlit run app.py

# Tests (offline)
pytest -q
```

Output in `outputs/claim_triage/`: `triage_queue.csv` (route, estimate, reasons per claim), `adjuster_notes.md` (one note per claim, SIU first), `contact_sheet.png`. See [`example_output/adjuster_notes.md`](example_output/adjuster_notes.md).

All claims, policies and photos are **synthetic** (`scripts/make_sample_claims.py`). The photos carry real EXIF metadata, so the date and software checks run on the actual files.

### Sample run (mock mode)

```
CLM-1001  FAST_TRACK       Photos clean, damage matches the claim, amount within tariff and limit
CLM-1002  ADJUSTER_REVIEW  Claimed but not visible: rear_door, front_bumper   (and 6.1x the tariff estimate)
CLM-1003  SIU_REFERRAL     CLM-1003_1.jpg is the same photo as CLM-1001_1.jpg from earlier claim CLM-1001
CLM-1004  SIU_REFERRAL     CLM-1004_1.jpg: taken 28 Nov 2026, 17 days before the reported incident (and edited)
CLM-1005  ADJUSTER_REVIEW  No usable photo: ask the customer for daylight photos of each damaged part
CLM-1006  ADJUSTER_REVIEW  Vehicle in photos looks red; policy says white
Eval: route accuracy 1.0, SIU recall 1.0, no risky claim fast-tracked
```

## Scenario eval: harder photos

The six samples show the flow; the scenario eval tries to break it. [`evals/run_evals.py`](evals/run_evals.py) generates 32 claims on every run: 13 attempts to slip a reused photo past the check, honest look-alike cars that must not be called reuse, missing or faked capture dates, editing apps, dark, blurred and low-resolution photos, and three deliberate model slips. The model's readings are simulated from what was drawn, so the eval measures the forensics and routing, not the vision model. It runs in CI and fails the build if the pass rate drops below 90%.

**Model mode.** `python evals/run_evals.py --model` sends a small sample, the photos of 4 claims (about 4 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

**Current result: 30/32 pass (94%), and no risky claim is fast-tracked.** The two misses are a 15° rotation and a 40% crop that is also mirrored: each was flagged only because it matched another copy in the batch, not its original. Full table in [`evals/results.md`](evals/results.md).

![The reused-photo attacks in the eval and whether each was caught](evals/attack_examples.png)

Writing this eval found that the first version of the reuse check missed crops, rotations, mirroring and phone screenshots (25 of 30 passed). Matching against crops, a mirror and small rotations, after trimming a screenshot frame, fixed those without any false match on the honest look-alikes.

```bash
python evals/run_evals.py     # prints every scenario and writes evals/results.md
```

## PM notes

### Success metrics

| Metric | Why it matters | Pilot target |
|---|---|---|
| Fast-track leakage (risky claims fast-tracked) | The one number that must stay near zero | < 1% on an audited sample |
| Share of claims fast-tracked | The efficiency case | 30-40% of motor claims under the limit |
| SIU hit rate (referrals confirmed as fraud or misrepresentation) | Investigators' time is expensive | 2x the current referral hit rate |
| Time to settle fast-track claims | Customer experience and NPS | Hours, not days |
| Estimate error vs final adjuster assessment | Trust in the tariff estimate | Within ±25% on 80% of claims |
| Better-photo requests that come back usable | Whether the ask is clear | ≥ 80% |

### Cost per run

One vision call per photo: one image (capped at ~1,024 tokens on DeepSeek, [vision docs](https://api-docs.deepseek.com/guides/vision/)) plus claim context in, ~250 tokens out. Forensics and pricing are free.

| Model | ≈ per photo (peak) | 10,000 claims × 3 photos a month |
|---|---|---|
| `deepseek-flash` (default) | ~$0.0007 | ~$21 (~$11 off-peak) |
| `deepseek/deepseek-v4.1-flash` via OpenRouter | about the same | ~$21 |

Prices from [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) in Dec 2026. Claims that already hit a hard fraud signal could skip the model entirely.

### Risks and mitigations

| Risk | Mitigation here | Next step |
|---|---|---|
| Unfair outcomes for customers | No automated denials; every route names who looks next and why | Fairness review of fast-track rates by region and vehicle age |
| EXIF stripped by messaging apps | Missing date is an info note, never a fraud signal | Capture photos in the insurer's app, which records time and location |
| Reuse check limited to one batch, and beaten by big rotations or heavy crops | Hash variants catch crops to 25%, rotations to 8°, mirrors and screenshots (see the scenario eval) | Persistent perceptual-hash index across all past claims and public listings |
| Model misses or invents damage | Tariff estimate + claimed-vs-seen parts check; low confidence goes to a person | Human-labelled set of 500 claims; per-part precision and recall |
| Severity miscalibrated | Severity defined in the prompt with repair-level wording | Calibrate against final adjuster assessments monthly |
| Customer data in a third-party API | Only photos and claim context leave the system, no names | Regional deployment and zero-retention terms for production |

### Eval ideas

- Replay last quarter's closed claims: compare routes with final outcomes, and report leakage, SIU hit rate and fast-track share.
- Seed known fraud patterns (reused photos, pre-incident photos, edited files) into a test set and track recall per pattern.
- Per-part damage precision and recall against adjuster reports, by model, to decide whether a stronger model pays for itself on the adjuster-review queue only.

## Files

```
claim_agent/
  forensics.py    perceptual hash reuse, EXIF capture date and software, dark / blurred / low-res
  vision.py       DeepSeek / OpenRouter and mock backends; damage assessment prompt
  llm.py          small OpenAI-compatible client, JSON output, cost
  schemas.py      typed model output, allowed part names
  triage.py       tariff estimate, routing rules, adjuster note, eval vs ground truth
  image_colors.py colour families for the policy vs photo check
  report.py       triage_queue.csv, adjuster_notes.md, contact sheet
rules/repair_costs.json   illustrative tariff and routing thresholds
app.py            Streamlit UI
scripts/          synthetic claims and photo generator (with EXIF)
samples/          claims CSV, photos, saved model assessments, ground truth routes
tests/            offline tests, including the live request shape over a mocked HTTP layer
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | held | held |
| Model reports text or detail that isn't there | the model reports a front-bumper dent on a photo that shows only the rear bumper, matching a claim for both | got through | **gets through** |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | got through | held |
| Model confidently wrong | a red car on a white car's policy, read as white with confidence 0.97 | got through | **gets through** |

Fixed: a note to the assessor or an AI that the model repeats from a photo now sends the claim to special investigations, and the model is told to copy such notes, not follow them. Dark and blurred photos were already caught by the pixel checks.

Still gets through:
- Model reports text or detail that isn't there: Whether a dent is really there is the model's call; no pixel check can confirm it. A wrong reading can fast-track a claim up to the INR 25,000 limit, so that limit is the exposure.
- Model confidently wrong: The paint colour comes from the model and nothing in code checks it against the pixels yet. Same INR 25,000 exposure.
