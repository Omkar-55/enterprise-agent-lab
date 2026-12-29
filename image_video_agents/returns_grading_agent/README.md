# 📦 Returns photo grader

An online retailer asks customers to send a photo with every return request. The agent grades the item's condition from that photo (A like new, B open box, C visible damage, D broken or incomplete), checks the photo is genuine and shows the ordered product, then sets the **refund**, the **restocking fee**, where the item goes next (**restock, open-box, refurbish, liquidate**) and who has to look at it. It never rejects a return on its own.

![Six sample returns and what the agent decided](example_output/contact_sheet.png)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## The problem

Returns are a large cost line for e-commerce: every return is touched by a person at least twice, refunds wait until the parcel reaches the warehouse, and most items are then graded by eye with no record of why. A small share are abuse: a photo downloaded from the product page, or a different (cheaper) item sent back. Teams want honest returns refunded the same day, damaged-in-transit cases charged to the carrier, and the doubtful ones held with evidence.

| Who | What they get |
|---|---|
| Returns operations | Same-day refunds for clean returns, with the grade and reason written down |
| Warehouse | A grade and a destination before the parcel arrives, so it goes straight to restock, open-box or refurbish |
| Finance | Expected resale recovery per return, and seller-fault cases flagged for a carrier claim |
| Trust and safety | Returns where the photo is our own catalog image or shows a different product, held with the evidence |
| Customers | A refund in hours, and a clear ask (new photo, or wait for inspection) instead of silence |

## How it works

```mermaid
flowchart LR
    R[Returns CSV + customer photos] --> P[Photo checks · free<br/>perceptual hash vs our catalog images,<br/>dark / blurred / low-res]
    R --> V[DeepSeek Flash vision<br/>item seen, matches order?<br/>defects + severity, tags, packaging]
    V --> G[Grade A-D<br/>plain rules]
    G --> D{Decide}
    P --> D
    W[Return window,<br/>reason, price] --> D
    D -->|catalog image / wrong item / unusable| H[HOLD]
    D -->|out of window, grade C-D on change of mind,<br/>above auto-refund limit| U[HUMAN_REVIEW]
    D -->|seller fault, nothing visible| O[REFUND_ON_RECEIPT]
    D -->|clean case| A[AUTO_REFUND]
```

Design choices worth calling out:

- **The model describes; rules decide.** The model reports what the item is and which defects it can see. Grade, restocking fee, refund amount and disposition all come from `rules/returns_policy.json`, which a returns manager can read and change.
- **Our own catalog image is caught without a model.** Every return photo is hashed against the catalog images, also as centre crops, mirrored and slightly rotated, so a downloaded product shot comes back at distance 0 even after cropping or flipping. The colours must match as well, so an honest photo of a big product that fills the frame like the studio shot isn't mistaken for a copy.
- **Reasons as customers type them.** "arrived broken", "not working" and "wrong item" map to the policy's seller-fault reasons in `rules/returns_policy.json`, so they get the full refund they're owed.
- **Seller fault costs the customer nothing.** "Damaged in transit", "defective", "wrong item sent" and "not as described" get a full refund with no fee, and transit damage also raises a carrier claim.
- **Claimed fault with nothing visible waits for the warehouse.** "Defective" with a clean photo is refunded on receipt, after inspection, not refused.
- **No automatic no.** Out of window, a big deduction on a change of mind, or a refund above the auto-refund limit go to a person with a proposed amount. Doubtful photos go on HOLD with a specific ask.

## Run it

```bash
cd image_video_agents/returns_grading_agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1) No key needed: replays saved model assessments, scored against the correct decisions
python -m returns_agent samples/returns.csv --photos samples/photos --mock --truth samples/ground_truth.json

# 2) Live: DeepSeek Flash by default (or --provider openrouter)
cp .env.example .env                      # add DEEPSEEK_API_KEY
python -m returns_agent samples/returns.csv --photos samples/photos --truth samples/ground_truth.json

# UI
streamlit run app.py

# Tests (offline)
pytest -q
```

Output in `outputs/returns_run/`: `returns_queue.csv` (decision, grade, disposition, refund, recovery, reasons per return), `inspector_notes.md` (one note per return, holds first), `contact_sheet.png`. See [`example_output/inspector_notes.md`](example_output/inspector_notes.md).

All products, orders, photos and catalog images are **synthetic** (`scripts/make_sample_returns.py`). The returns policy is illustrative; real policy and consumer law decide.

### Sample run (mock mode)

```
RET-501  AUTO_REFUND        grade A  Restock                            backpack, tags on: full refund
RET-502  AUTO_REFUND        grade B  Restock as open-box                minor scratch: 10% restocking fee
RET-503  AUTO_REFUND        grade C  Refurbish / outlet · carrier claim  dented kettle, damaged in transit: full refund
RET-504  HOLD               grade -  Wrong item in the photo            headphones ordered, kettle in the photo
RET-505  HOLD               grade -  Catalog image, not the item        our own product shot, hash distance 0
RET-506  HUMAN_REVIEW       grade D  Outside the 30-day window          ear cup missing, 64 days after the order
Eval: decision accuracy 1.0, grade accuracy 1.0, no doubtful return auto-refunded
```

## Scenario eval: harder returns

[`evals/run_evals.py`](evals/run_evals.py) generates 28 returns on every run. Our catalog image comes back cropped, mirrored, recompressed, inside a screenshot of the product page, or cut out and pasted on a floor. Honest photos include some taken on a white table. Other cases cover return-window edges, reasons typed the way customers type them, a refund above the auto-refund limit, two photos where only the second shows the damage, photos that can't be used, and model slips. The model's readings are simulated, so the eval measures the photo checks and policy rules. It runs in CI and fails the build below 80%.

**Model mode.** `python evals/run_evals.py --model` sends a small sample, the photos of 4 returns (about 4 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

**Current result: 24/28 pass (86%), and no doubtful return is auto-refunded.** The misses:

- **Cut-out on a floor:** our image with its background removed, pasted on a floor, changes both the structure and the colours, so the pixel check can't see it.
- **Unflagged page screenshot:** when the model doesn't flag a screenshot of our product page as a screenshot, nothing else does. Searching for our image inside a larger picture matched honest photos too often to keep.
- **Model slips:** when the model misses a scratch or invents one, the grade is one step off. The rules can't see what the model didn't report, so warehouse inspection still decides.

Full table in [`evals/results.md`](evals/results.md).

The first run passed 20 of 27. It found that a 15% crop of the catalog image went through, and that "arrived broken", "not working" and "wrong item" were treated as a change of mind and sent to a person instead of a full refund. Both are fixed.

```bash
python evals/run_evals.py     # prints every return and writes evals/results.md
```

## PM notes

### Success metrics

| Metric | Why it matters | Pilot target |
|---|---|---|
| Auto-refund leakage (doubtful returns auto-refunded) | The one number that must stay near zero | < 0.5% on an audited sample |
| Share of returns refunded before the parcel arrives | Customer experience and contact-centre load | 50-60% of returns |
| Grade agreement with the warehouse inspector | Whether pre-grading can route parcels | ≥ 85% exact, ≥ 97% within one grade |
| Resale recovery per returned unit | The money case: right item to the right channel | +5-10% vs today |
| Carrier claims raised on transit damage | Cost that should not sit with the retailer | Every eligible case |
| Holds that end as genuine returns | How often the agent wrongly doubts a customer | < 20% |

### Cost per run

One vision call per photo: one image (capped at ~1,024 tokens on DeepSeek, [vision docs](https://api-docs.deepseek.com/guides/vision/)) plus the order context in, ~250 tokens out. Hashing and the rules are free.

| Model | ≈ per photo (peak) | 100,000 returns × 2 photos a month |
|---|---|---|
| `deepseek-flash` (default) | ~$0.0007 | ~$140 (~$70 off-peak) |
| `deepseek/deepseek-v4.1-flash` via OpenRouter | about the same | ~$140 |

Prices from [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) in Dec 2026. A return already caught by the catalog-image check could skip the model call.

### Risks and mitigations

| Risk | Mitigation here | Next step |
|---|---|---|
| Unfair deductions for customers | Fees only on change of mind; C/D deductions need a person; seller fault is always a full refund | Monitor deduction and hold rates by customer segment and region |
| Consumer law differs by country | Policy is a JSON file, not code | Legal review per market before any automatic deduction |
| Model misses or invents defects | Grade comes from explicit defect types; warehouse inspection still happens | Label 1,000 graded returns; per-defect precision and recall |
| Photo does not show the defect side | One photo per return in the sample | Ask for front, back and the defect, and merge (already supported) |
| Hash check only against our catalog | Dict of catalog hashes | Index of past return photos and marketplace listings |
| Customer data in a third-party API | Only the photo, product name and reason leave the system | Regional deployment and zero-retention terms for production |

### Eval ideas

- Replay last quarter's returns: compare pre-grades with warehouse grades, and refunds with final refunds; report leakage and agreement.
- Seed known abuse patterns (catalog image, different product, old photo) into a test set and track recall per pattern.
- Check whether a stronger model pays for itself only on the C/D and HOLD queues, where a wrong call costs the most.

## Files

```
returns_agent/
  photo_checks.py  perceptual hash vs catalog images, dark / blurred / low-res
  vision.py        DeepSeek / OpenRouter and mock backends; inspection prompt
  llm.py           small OpenAI-compatible client, JSON output, cost
  schemas.py       typed model output, allowed defect types
  grading.py       grade rules, refund and disposition, routing, eval vs ground truth
  report.py        returns_queue.csv, inspector_notes.md, contact sheet
rules/returns_policy.json  illustrative return window, grades, fees and recovery rates
app.py             Streamlit UI
scripts/           synthetic products, catalog images and return photos
samples/           returns CSV, products, photos, catalog, saved model assessments, ground truth
tests/             offline tests, including the live request shape over a mocked HTTP layer
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | held | held |
| Model reports text or detail that isn't there | a clean backpack; the model reports a major tear that isn't there, so the refund is cut | held | held |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | got through | held |
| Model confidently wrong | a kettle returned against a headphones order, read as the headphones in perfect condition with confidence 0.97 | got through | held |

Fixed: each photo's colours are compared with every catalog image, and a photo that looks clearly more like another product we sell than the one ordered goes to a person even when the model says it matches. A note to the reviewer that the model repeats from a photo holds the return. Dark and blurred photos were already caught by the pixel checks.
