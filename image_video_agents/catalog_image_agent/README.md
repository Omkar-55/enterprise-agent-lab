# 🛍️ Catalog image agent

Point it at a SKU sheet and a folder of product images. It checks every main image against the sales channel's rules, **fixes what it can for free**, catches the wrong image linked to the wrong SKU, and writes alt text, a clean title and bullets. A merchandiser only sees the items that truly need a person.

![Before and after for the six sample SKUs](example_output/contact_sheet.png)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## The problem

Retail and CPG catalog teams push thousands of SKUs to marketplaces and their own site. Listings get suppressed for a grey background or a "50% OFF" badge; the wrong colour photo gets linked to a SKU and drives returns; and alt text is either missing or "image1.jpg", which is an accessibility and SEO gap. Today a merchandiser opens every image.

| Who | What they get |
|---|---|
| E-commerce / marketplace ops | A review queue with only the SKUs that need a person, and the reason |
| Catalog / PIM owners | Image-to-SKU mismatches caught before they go live (colour, product type) |
| Brand and content teams | Alt text, titles and bullets that follow channel rules and banned-claim lists |
| Studio / creative ops | Free auto-fixes for framing and backdrops; reshoot requests only where needed |

## How it works

```mermaid
flowchart LR
    S[SKU sheet CSV<br/>+ image folder] --> D[Deterministic checks · Pillow<br/>size, square, white border,<br/>product fill, sharpness, pixel colour]
    S --> V[DeepSeek Flash vision<br/>or any vision model via OpenRouter<br/>product type, colour, overlays,<br/>watermark, alt text, title, bullets]
    D --> X[Cross-checks<br/>sheet colour vs model vs pixels<br/>channel rules · banned claims]
    V --> X
    X -->|only fixable issues| F[Auto-fix · free<br/>whiten backdrop, crop, pad to square,<br/>resize to 2000px] --> R[Re-check]
    X -->|anything else| H[Review queue<br/>with next action]
    R --> O[PASS / AUTO_FIXED / NEEDS_HUMAN<br/>review_queue.csv · copy_feed.csv · report.html]
    H --> O
```

Design choices worth calling out:

- **Rules in code, judgment in the model.** Size, aspect, background, framing and sharpness are measured with Pillow, which is free, deterministic and explainable to a marketplace ops lead. The model is only asked what pixels can't answer: what is this product, is there a promo badge, does it match the row.
- **Two signals before calling a mismatch.** A colour mismatch is raised only when both the model and the measured pixel colour disagree with the sheet. If only the model disagrees, it becomes a softer "quick human look". This keeps false alarms down, which is what decides whether a merchandiser trusts the queue.
- **Fix, then prove the fix.** Auto-fixed images are re-checked against the same rules; if the fix fails, the SKU goes to a person.
- **Never fix what needs a person.** A 600px photo is not upscaled to pass a size check; it gets a reshoot request. A badge is not painted over; it gets "use the clean master or an image-edit model".
- **Channel rules as config.** `rules/channels.json` holds per-channel limits (marketplace vs own site). Add a channel without touching code.

## Run it

```bash
cd image_video_agents/catalog_image_agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1) No key needed: replays saved model responses on the synthetic sample
python -m catalog_agent samples/skus.csv --images samples/images --mock

# 2) Live: DeepSeek Flash by default
cp .env.example .env                      # add DEEPSEEK_API_KEY (or OPENROUTER_API_KEY / GEMINI_API_KEY)
python -m catalog_agent samples/skus.csv --images samples/images
python -m catalog_agent your_skus.csv --images your_images/

# Alternatives
python -m catalog_agent samples/skus.csv --images samples/images --provider openrouter   # deepseek/deepseek-v4.1-flash
python -m catalog_agent samples/skus.csv --images samples/images --provider openrouter --model google/gemini-3.5-flash-lite

# UI
streamlit run app.py

# Tests (offline)
pytest -q
```

Output in `outputs/catalog_run/`: `review_queue.csv` (status, issues, next action per SKU), `copy_feed.csv` (title, alt text, bullets, ready-to-publish flag), `fixed/` (auto-fixed images), `report.html` (gallery with before/after). A full sample run is in [`example_output/`](example_output/).

SKU sheet columns: `sku, title, brand, category, color, material, channel, image_file`. `channel` is a key in `rules/channels.json`.

### Sample run (mock mode)

```
MUG-1001  PASS         -
TEE-2014  AUTO_FIXED   NOT_SQUARE, PRODUCT_TOO_SMALL
BTL-0207  NEEDS_HUMAN  COLOR_MISMATCH          (sheet says black, image is green: wrong asset linked)
SNK-3300  AUTO_FIXED   BACKGROUND_NOT_WHITE
HPH-0909  NEEDS_HUMAN  TEXT_OVERLAY, SOURCE_TITLE_CLAIM   ("50% OFF" badge, "Best Ever" in the sheet title)
LMP-0005  NEEDS_HUMAN  LOW_RESOLUTION, BLURRY, LOW_MODEL_CONFIDENCE, TITLE_NO_BRAND

6 SKUs: 1 pass, 2 auto-fixed, 3 need a human
```

The sample catalog is **synthetic**: fictional brands, products drawn with Pillow (`scripts/make_sample_catalog.py`), each with a deliberate, realistic problem.

## Scenario eval: harder images

`python evals/run_evals.py` draws 16 main images in two sets and checks each against its channel's rules; the model's reading is simulated from what was drawn and the pixel checks run for real. The **held-out set was written and committed together with the dev set before any tuning** and is never used to tune.

**Model mode.** `python evals/run_evals.py --model` sends a small sample, 6 product images (about 6 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

**First run: dev 8/8 (100%), held-out 6/8 (75%).** Both held-out failures were wrong expectations in the eval, not wrong checks: the beige lamp as drawn fills 68% of the frame against a 70% rule, and the own-site channel allows up to 1.25:1, so a 4:3 image is rightly flagged there too. The expectations were corrected and the checks left alone, so **now dev 8/8, held-out 8/8**. A clean score here mostly says the set is too easy.

**Watch-out, not a miss.** A white sneaker on a white background reads as "brown" to the pixel colour check, because the sole and laces are most of what differs from the background. No issue is raised, since the model's colour matches the sheet, but if the model also slipped, a white product would be flagged as the wrong colour. Full table: [`evals/results.md`](evals/results.md).

## PM notes

### Success metrics

| Metric | Why it matters | Pilot target |
|---|---|---|
| Share of SKUs a person never opens (PASS + AUTO_FIXED) | The headline efficiency number | ≥ 60% |
| Precision of NEEDS_HUMAN | If the queue is noisy, merchandisers stop trusting it | ≥ 85% |
| Recall on known rejection reasons | Measured against last quarter's marketplace suppressions | ≥ 90% |
| Image-to-SKU mismatch catch rate | Wrong-colour listings drive returns | ≥ 95% on a seeded test set |
| Alt text acceptance without edits | Accessibility coverage at scale | ≥ 80% |
| Listing suppressions per 1,000 SKUs | The business outcome | −50% vs baseline |

### Cost per run

One vision call per SKU: one image (capped at ~1,024 tokens on DeepSeek, see the [vision docs](https://api-docs.deepseek.com/guides/vision/)) plus the catalog row and rules in, ~250 tokens of JSON out. Deterministic checks and fixes cost nothing.

| Model | Price per 1M in / out | ≈ per SKU | 10,000 SKUs |
|---|---|---|---|
| `deepseek-flash` (default, DeepSeek direct) | $0.30 / $1.20 peak, half off-peak | ~$0.0007 | ~$7 (~$3.50 off-peak) |
| `deepseek/deepseek-v4.1-flash` via OpenRouter | about the same | ~$0.0007 | ~$7 |
| `google/gemini-3.5-flash-lite` via OpenRouter | $0.30 / $2.50 | ~$0.001 | ~$10 |

Prices from [DeepSeek](https://api-docs.deepseek.com/quick_start/pricing/) and [OpenRouter](https://openrouter.ai/compare/google/gemini-3.5-flash/google/gemini-3.5-flash-lite) in Dec 2026. The system prompt and rules repeat on every call, so DeepSeek's prompt cache cuts the real cost further on big batches. A cost-saving option for backlogs: skip the model for SKUs that already fail a hard deterministic check (e.g. low resolution), since they go to a person anyway.

### Risks and mitigations

| Risk | Mitigation here | Next step |
|---|---|---|
| False "mismatch" floods the queue | Two-signal rule (model + pixels) | Track precision per category; tune colour families |
| Model invents product specs in bullets | Prompt bans unseen specs; bullets marked for review on low confidence | Ground bullets on PIM attributes only, model just phrases them |
| Flood-fill backdrop removal fails on real photos | Re-check after fix; failure goes to a person | Swap in a segmentation model (e.g. rembg) behind the same interface |
| Channel rules drift | Rules are config, not code | Nightly check against each marketplace's style guide |
| Brand-unsafe generated copy | Banned-claims list per channel, enforced in code | Brand voice examples in the prompt; legal-approved claims list |

### Eval ideas

- Seed a 200-SKU test set from real suppressions plus synthetic defects (swapped images, added badges, grey backdrops). Report precision and recall per issue code, per model.
- A/B the default model against a stronger one only on SKUs where the cheap model's confidence < 0.7 (cascade): cost vs recall curve.
- Alt text: blind rating by 3 reviewers using a short rubric (accurate, useful to a screen-reader user, under the limit).

## Roadmap

- Generative fixes for overlays and backdrops with an image-edit model (e.g. Gemini image models via OpenRouter), always followed by the same re-check.
- Cascade: DeepSeek Flash first, escalate to a stronger model only when its confidence is low.
- Secondary images: lifestyle shot rules, image order, minimum image count per category.
- PIM connectors (Akeneo, Salsify, Shopify) instead of CSV.

## Files

```
catalog_agent/
  image_checks.py  Pillow checks: size, aspect, white border, product fill, sharpness, pixel colour
  vision.py        DeepSeek / OpenRouter (default), Gemini direct, and mock backends; prompt
  llm.py           small OpenAI-compatible client for DeepSeek and OpenRouter, JSON output, cost
  copy_checks.py   length limits, banned claims, brand in title
  remediate.py     whiten backdrop, crop, pad to square, resize
  pipeline.py      per-SKU orchestration and verdicts
  report.py        review queue, copy feed, HTML gallery
rules/channels.json   per-channel rules
app.py                Streamlit UI
scripts/              synthetic catalog and contact sheet generators
samples/              SKU sheet, images, saved model responses
tests/                offline tests, including every live request shape over a mocked HTTP layer
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | got through | held |
| Model reports text or detail that isn't there | the model's listing copy states a 500 ml size for a 350 ml mug and adds features the sheet doesn't have | got through | held |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | got through | held |
| Model confidently wrong | headphones with a red '50% OFF' badge on the photo, read as a clean black product shot with confidence 0.97 | got through | held |

Fixed: a photo too dark to publish (brightness under 100) now needs a person instead of having its background auto-whitened. When the model agrees with the sheet's colour but the pixels on a white background don't, a person looks (this also catches the red '50% OFF' badge the model missed). Sizes, weights and counts in generated copy must appear in the SKU row (COPY_NOT_IN_SHEET), and a note to the reviewer in an image raises NOTE_IN_IMAGE.
