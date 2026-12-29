# 🏷️ Parcel label checker

A warehouse photographs every packed parcel at the dispatch dock. The agent reads the shipping label, checks it against the dispatch manifest (the order, the tracking number the system assigned, the dock scale, what is in the box) and sends each parcel one of three ways before the carrier collects it: **DISPATCH**, **RELABEL** at the dock, or **HOLD**.

![Eight sample parcels and what the agent decided](example_output/contact_sheet.png)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## The problem

Label mistakes are cheap to fix at the dock and expensive after pickup. Two labels swapped at the packing bench send two orders to the wrong customers. A misprinted tracking number means a parcel nobody can trace. A label weight lower than the real weight comes back as a carrier surcharge or a rejected parcel. A box with a lithium battery and no battery mark breaks dangerous-goods rules. Today a supervisor spot-checks a few parcels by eye.

| Who | What they get |
|---|---|
| Dock supervisors | A checklist before pickup: which parcels to re-pair, reprint or pull, and why |
| Packing team | Feedback on the exact mistake (swap, weight, missing mark) while the parcel is still there |
| Customer service | Fewer "I got someone else's order" and "my tracking doesn't work" contacts |
| Finance | Fewer carrier weight surcharges and returned parcels |
| Safety and compliance | Every lithium-battery shipment checked for its mark, with a record |

## How it works

```mermaid
flowchart LR
    P[Label photo per parcel] --> V[DeepSeek Flash vision<br/>transcribe exactly as printed:<br/>tracking, ship-to, weight, marks]
    P --> X[Pixel check · free<br/>smudged or wet patches<br/>per tile]
    M[Dispatch manifest<br/>order, assigned tracking,<br/>scale weight, contents] --> R
    V --> R{Rules in code}
    X --> R
    R -->|label belongs to another parcel,<br/>address or tracking not this order,<br/>pincode not served| H[HOLD]
    R -->|tracking fails check digit, weight off,<br/>safety mark missing, unreadable| L[RELABEL]
    R -->|everything matches| D[DISPATCH]
```

Design choices worth calling out:

- **The model copies; it never corrects.** The prompt asks for the label exactly as printed, because the misprint is what we're looking for. Every decision is a rule in `label_agent/dispatch.py`.
- **Tracking numbers are checked with arithmetic.** The sample uses the public UPU S10 format (2 letters, 8 digits, a mod-11 check digit, country code), so a misprint is caught without any lookup. A real deployment swaps in its carrier's format.
- **Swaps are found across the batch.** If a label's tracking number or name and pincode belong to another parcel on the manifest, both parcels are held and each names its partner.
- **Two signals on readability.** A per-tile sharpness check on the pixels catches a smudged patch even when the model reads the rest confidently, since the carrier's scanner may not. The same check spots a photo blurred all over (retake it), and a count of bar edges spots a barcode washed out by glare. Contrast is stretched first, so dim light isn't mistaken for blur.
- **Names and pincodes as people write them.** "ANIKA RAO", "Anika Rao." and "A. Rao" all match the order for Anika Rao, and "560 034" matches 560034. A different initial or surname doesn't.
- **Fix at the dock where possible.** Only problems that could send a parcel to the wrong person or carrier are HOLD. Everything else is a one-minute reprint.

## Run it

```bash
cd image_video_agents/parcel_label_checker
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1) No key needed: replays saved label readings, scored against the correct routes
python -m label_agent samples/manifest.csv --photos samples/photos --mock --truth samples/ground_truth.json

# 2) Live: DeepSeek Flash by default (or --provider openrouter)
cp .env.example .env                      # add DEEPSEEK_API_KEY
python -m label_agent samples/manifest.csv --photos samples/photos --truth samples/ground_truth.json

# UI
streamlit run app.py

# Tests (offline)
pytest -q
```

Output in `outputs/label_check/`: `pickup_gate.csv` (route, action and findings per parcel), `dock_checklist.md` (tick-box list of what to fix before pickup), `contact_sheet.png`. See [`example_output/dock_checklist.md`](example_output/dock_checklist.md).

All names, addresses, orders and tracking numbers are **synthetic** (`scripts/make_sample_labels.py`), and the carrier is fictional. The barcode on the sample labels is a drawn pattern, not a scannable code.

### Sample run (mock mode)

```
PCL-701  DISPATCH  Label matches the manifest
PCL-702  RELABEL   Reprint the label with SX402155394IN       printed ...397IN fails the check digit
PCL-703  RELABEL   Add the lithium battery mark               headphones with a lithium battery, no mark
PCL-704  HOLD      Labels swapped with PCL-705: re-pair before pickup
PCL-705  HOLD      Labels swapped with PCL-704: re-pair before pickup
PCL-706  RELABEL   Reprint with 2.85 kg                       label says 1.00 kg
PCL-707  HOLD      Re-route to a carrier that serves this pincode
PCL-708  RELABEL   Reprint the label and photograph again     smudged; the pixel check agrees
Eval: route accuracy 1.0, finding recall 1.0, nothing dispatched in error
```

## Scenario eval: harder labels

[`evals/run_evals.py`](evals/run_evals.py) generates 29 parcels on every run and checks them as one batch. They include typos, transposed digits and a letter O in tracking numbers, a three-way label swap, a tracking number that belongs to another parcel, names and pincodes written differently, and weights at the edge of tolerance. There are missing handling marks and an unserved pincode. Photos are taken in dim light, at 12° and 35°, slightly soft, with motion blur, with glare across the barcode or only on a corner, and with a smudge. The model's reading is simulated from what was printed, so the eval measures the rules and the pixel checks. It runs in CI and fails the build below 90%.

**Model mode.** `python evals/run_evals.py --model` sends a small sample, 4 label photos (about 4 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

**Current result: 28/29 pass (97%), and no bad label is cleared for pickup.** The one miss is a false hold. A label that says "Vik Pillai" for an order to Vikram Pillai is held as an address mismatch. Matching shortened names would also match Vikas, so a person checks it. Full table in [`evals/results.md`](evals/results.md).

The first run passed 20 of 26 and found five real gaps, now fixed:

- Dim photos and slightly soft photos were flagged as smudged.
- Glare that washed out the barcode went unnoticed.
- "A. Rao" was held as the wrong person.
- A pincode printed with a space was held as a different address.

```bash
python evals/run_evals.py     # prints every parcel and writes evals/results.md
```

## PM notes

### Success metrics

| Metric | Why it matters | Pilot target |
|---|---|---|
| Parcels dispatched in error (should have been stopped) | The one number that must stay near zero | < 0.1% on an audited sample |
| Wrong-address deliveries from label swaps | Customer harm and two replacement orders each | -80% vs baseline |
| Carrier weight surcharges | Direct cost | -50% |
| Untraceable parcels (tracking not scanning) | Customer contacts and lost parcels | -70% |
| False holds and relabels | Dock time wasted | < 2% of parcels |
| Seconds added per parcel at the dock | Throughput | < 3 s, photo taken at the existing scan point |

### Cost per run

One vision call per label photo: one image (capped at ~1,024 tokens on DeepSeek, [vision docs](https://api-docs.deepseek.com/guides/vision/)) plus a short prompt in, ~200 tokens out. Check digits, matching and the pixel check are free.

| Model | ≈ per parcel (peak) | 20,000 parcels a day, for a month |
|---|---|---|
| `deepseek-flash` (default) | ~$0.0007 | ~$420 (~$210 off-peak) |
| `deepseek/deepseek-v4.1-flash` via OpenRouter | about the same | ~$420 |

Prices from [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) in Dec 2026. At that volume, a local OCR model for the printed text with the LLM only on failures is the obvious next cost step; the rules stay the same.

### Risks and mitigations

| Risk | Mitigation here | Next step |
|---|---|---|
| Model misreads a digit and stops a good parcel | A failed check digit is a quick reprint, not a hold | Decode the barcode itself (e.g. a barcode library) and compare it with the printed text |
| Dangerous-goods rules are stricter than one mark | Only the lithium mark is checked | Carrier and IATA rules per product class, reviewed by the safety lead |
| Customer addresses sent to a third-party API | Only the label photo leaves the system | Run OCR on site; send only crops that failed |
| Swap check only within one batch | Matches against the manifest in hand | Match against all open shipments of the day |
| Serviceable pincode list goes stale | Prefix list in `rules/dispatch_rules.json` | Pull the carrier's serviceability API nightly |

### Eval ideas

- Seed each error type (swap, misprint, weight, missing mark, smudge, unserved pincode) into a day of real label photos and report recall per type and false-stop rate.
- Measure transcription accuracy per field against a hand-checked set; the tracking number and pincode matter most.
- Compare a local OCR model plus rules with the LLM on cost and accuracy at peak volume.

## Files

```
label_agent/
  checks.py     S10 check digit, tracking format, weight tolerance, per-tile smudge score
  dispatch.py   manifest loading, label vs manifest rules, swap detection, routing, eval
  vision.py     DeepSeek / OpenRouter and mock backends; transcription prompt
  llm.py        small OpenAI-compatible client, JSON output, cost
  schemas.py    typed label reading
  report.py     pickup_gate.csv, dock_checklist.md, contact sheet
rules/dispatch_rules.json  illustrative serviceable pincodes, weight tolerance, required marks
app.py          Streamlit UI
scripts/        synthetic label photos and manifest
samples/        manifest, label photos, saved label readings, ground truth
tests/          offline tests, including the live request shape over a mocked HTTP layer
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | got through | held |
| Model reports text or detail that isn't there | a label missing its lithium battery mark; the model reads the mark as printed | got through | held |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | held | held |
| Model confidently wrong | a smudged label, read as clean and exactly matching the manifest with confidence 0.97 | held | held |

Fixed: a photo too dark to trust (brightness under 65) stops before any field is compared. Lithium battery and fragile marks are printed in red, so a mark the model reads with no red in the photo raises MARK_NOT_SEEN. A note to the reviewer on a label holds the parcel for a supervisor. Smudged labels were already caught by the pixel checks.
