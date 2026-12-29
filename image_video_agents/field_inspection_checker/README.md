# 🔧 Field inspection checker

When a field technician closes a job, the agent checks the photos they uploaded: **every required shot is there and readable**, the meter reading and serial in the photos **match the job sheet**, and the photos were **taken at the site, during the job, and not reused from another job**. Each job is accepted, returned to the technician with exactly what to fix, or sent to audit.

![Checklist per job: each required shot, missing ones marked](example_output/checklist.png)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## The problem

Utilities, telecoms and facility-services firms close thousands of field jobs a day. The photo evidence is checked by a back-office team days later, if at all. By then a wrong final meter reading has already gone to billing, a missing seal photo means a second truck roll, and photos copied from an earlier job go unnoticed.

| Who | What they get |
|---|---|
| Technicians | A message right away: "missing photo: tamper seal", while they are still on site |
| Back-office / job closure team | Only the jobs that need a person, each with the reason |
| Billing | Final readings checked against the meter photo before the bill is raised |
| Field quality / audit | Jobs where photo location, time or reuse suggest the work was not done as reported |

## How it works

```mermaid
flowchart LR
    J[Jobs CSV + photos] --> M[Photo metadata · free<br/>EXIF time vs job window,<br/>GPS vs site geofence,<br/>sharpness, reuse hash]
    J --> V[DeepSeek Flash vision<br/>which shot is this,<br/>read meter, serial, seal, site board]
    M --> C{Checklist + cross-checks<br/>rules/checklists.json}
    V --> C
    C -->|place, time or reuse problem| A[AUDIT]
    C -->|missing, unreadable, typo| R[RETURN_TO_TECH<br/>with the exact fix]
    C -->|all good| OK[ACCEPT]
```

Design choices worth calling out:

- **Two kinds of "not OK".** A missing or blurred photo, or a typo in the job sheet, is something the technician can fix, so it goes back to them with the fix spelled out. A photo taken 33 km away, a day early, or copied from another job is not a technician fix; it goes to audit and the technician is not messaged.
- **Location and time come from the file, not the model.** EXIF GPS is checked against the site's coordinates with a geofence, and the capture time against the job's close time. Free, exact and explainable.
- **Pixels can overrule the model.** If the serial photo is blurred, the job is returned even when the model claims to read it (there is a test for exactly that).
- **The reading that gets billed is checked.** A final reading on the job sheet that differs from the photo (7351.2 vs 7315.2 kWh in the sample) is caught before billing.
- **Look-alike characters are not fraud.** Serial differences that are only O/0, I/1, S/5 are noted, not escalated.

## Run it

```bash
cd image_video_agents/field_inspection_checker
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1) No key needed: replays saved model readings, scored against ground truth
python -m inspect_agent samples/jobs.csv --photos samples/photos --mock --truth samples/ground_truth.json

# 2) Live: DeepSeek Flash by default (or --provider openrouter)
cp .env.example .env                      # add DEEPSEEK_API_KEY
python -m inspect_agent samples/jobs.csv --photos samples/photos --truth samples/ground_truth.json

# UI
streamlit run app.py

# Tests (offline)
pytest -q
```

Output in `outputs/field_review/`: `job_review.csv` (verdict, findings, message to the technician), `summary.md`, `checklist.png`. See [`example_output/summary.md`](example_output/summary.md).

Jobs, sites, serials and photos are **synthetic** (`scripts/make_sample_jobs.py`). The photos carry real EXIF capture times and GPS coordinates, so the location and time checks run on the actual files.

### Sample run (mock mode)

```
JOB-201  ACCEPT
JOB-202  RETURN_TO_TECH  missing photo: tamper seal fitted on the new meter terminal cover
JOB-203  RETURN_TO_TECH  JOB-203_serial.jpg is not readable; retake the new meter serial photo; final reading on the
                         job sheet is 7351.2 kWh but the photo shows 7315.2 kWh; correct the sheet
JOB-204  AUDIT           JOB-204_old_meter.jpg taken 32.9 km from BLR-0701 (and 3 more photos); taken 22 h before the job was closed
JOB-205  AUDIT           JOB-205_serial.jpg is the same photo as JOB-201_serial.jpg from JOB-201; serial plate shows MTR48213K,
                         job sheet says MTR81554D
Eval: verdict accuracy 1.0, no missed or extra findings
```

## Scenario eval: harder jobs

`python evals/run_evals.py` builds 16 meter-replacement jobs (photos with EXIF time and GPS) in two sets. The model's reading of each photo is simulated from what was drawn; EXIF, the geofence, the time window, reuse hashing and sharpness run for real. The **held-out set was written and committed together with the dev set before any tuning** and is never used to tune.

**Model mode.** `python evals/run_evals.py --model` sends a small sample, the photos of 2 jobs and their reference job (about 32 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

**First run, before any fixes: dev 7/8 (88%), held-out 6/8 (75%).** The dev miss was real: a serial-plate photo copied from an earlier job and cropped by 7% on each side was not recognised as reused, because the whole-frame hash moved too far. Reuse now compares centre crops at six scales against the other photo.

**Now: dev 8/8 (100%), held-out 6/8 (75%).**

**Known misses (held-out).**
- A reused photo that was mirrored isn't caught. Only crops are compared; a mirrored probe wasn't added after seeing this miss, to keep the held-out score honest. The serial mismatch still sends that job to audit here, but a reused photo of the right serial would pass.
- If the model misreads the meter display, the job goes back to the technician for a reading mismatch that isn't there. The reading comes only from the model.

The six crop scales also bring an honest photo from another site closer to a match: in this set the nearest honest pair sits at 26 against the reuse limit of 20. Full table: [`evals/results.md`](evals/results.md).

## PM notes

### Success metrics

| Metric | Why it matters | Pilot target |
|---|---|---|
| Repeat visits caused by missing photos | Each one is a truck roll | −50% (fixes requested while the tech is on site) |
| Billing corrections from wrong final readings | Customer complaints and revenue leakage | −80% |
| Back-office review time per job | The efficiency case | Only RETURN and AUDIT jobs reviewed |
| Audit hit rate | Auditors' time is limited | ≥ 30% of AUDIT jobs confirmed as a real issue |
| False returns (tech disputes the request) | Technicians stop trusting it otherwise | < 5% |

### Cost per run

One vision call per photo: one image (capped at ~1,024 tokens on DeepSeek, [vision docs](https://api-docs.deepseek.com/guides/vision/)) plus job context in, ~120 tokens out. Metadata checks are free.

| Volume | ≈ cost with `deepseek-flash` (peak) |
|---|---|
| One job, 4 photos | ~$0.002 |
| 5,000 jobs a day | ~$10 a day (~$5 off-peak) |

Prices from [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) in Dec 2026.

### Risks and mitigations

| Risk | Mitigation here | Next step |
|---|---|---|
| GPS drift in basements or dense areas | Geofence is a setting (250 m here) | Per-site geofence; fall back to the site-board photo when GPS is weak |
| EXIF stripped by the upload path | Missing time or GPS returns the job for a retake, it is not an audit | Capture inside the field app, which records time and location itself |
| Model misreads digits | Blur check overrides the model; reading mismatch asks a person to correct, never auto-edits | Second read on a crop of the display; confidence threshold per shot |
| Technicians feel watched | Audits go to quality, not to the technician; returns are specific and fixable | Share the checklist and the rules with the field team up front |

### Eval ideas

- Replay a month of closed jobs: compare verdicts with later billing corrections, repeat visits and audit outcomes.
- Measure digit accuracy on meter displays and serial plates by lighting condition (daylight, indoor, flash).
- Track how many returns are fixed within the same visit, which is the real value of an immediate check.

## Files

```
inspect_agent/
  photo_meta.py  EXIF capture time and GPS, geofence distance, sharpness, brightness, reuse hash
  vision.py      DeepSeek / OpenRouter and mock backends; shot classification and reading prompt
  llm.py         small OpenAI-compatible client, JSON output, cost
  schemas.py     typed photo reading
  check.py       checklist, cross-checks with the job sheet, verdicts, technician message, eval
  report.py      job_review.csv, summary.md, checklist contact sheet
rules/checklists.json   required shots per job type and limits (time window, geofence, tolerance)
app.py           Streamlit UI
scripts/         synthetic job and photo generator (with EXIF time and GPS)
samples/         jobs CSV, photos, saved model readings, ground truth
tests/           offline tests, including the live request shape over a mocked HTTP layer
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | got through | held |
| Model reports text or detail that isn't there | a serial plate too blurred to read; the model reads the job sheet's serial off it | got through | held |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | got through | held |
| Model confidently wrong | the meter display shows 4821.6 kWh, the job sheet says 4900.0, and the model reads 4900.0 | got through | **gets through** |

Fixed: each photo's brightness, and for photos whose digits are read (meter display, serial plate, site board) its sharpness, are measured from the pixels; a photo below the limits is returned to the technician whatever the model says, and its reading isn't used. A note to the reviewer in a photo sends the job to audit. The first version applied the sharpness limit to the seal photo too and failed dev D05 (a plain seal-less photo); the limit now covers only photos that are read.

Still gets through:
- Model confidently wrong: The meter reading is read only by the model; no code reads the display digits. A wrong reading that happens to match the sheet bills the customer on it. The model isn't shown the sheet's number, which makes an exact match less likely, but nothing checks it.
