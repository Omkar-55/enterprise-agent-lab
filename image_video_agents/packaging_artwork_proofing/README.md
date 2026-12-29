# 🧾 Packaging artwork proofing

Before a pack goes to print, every new artwork proof has to match the approved copy, meet the labelling basics, and change **only** what the change request asked for. The agent reads the proof, compares every field with the **copy deck**, checks allergens are in bold, the net quantity is the right form and **measured** height, the vegetarian mark is there and the **EAN-13 check digit** is right, and runs a **pixel diff** against the last approved artwork, so an edit nobody asked for is caught even when the text looks fine. Each proof comes back **APPROVE** or **RETURN_TO_DESIGN**, marked up.

![Four sample proofs, marked up](example_output/contact_sheet.png)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## The problem

Packaging errors are expensive and public: a reprint of a print run, a product recall over an allergen that wasn't emphasised, a barcode that won't scan at the till. Proofing is done by eye across rounds of PDFs, and the hardest error to spot is a change nobody asked for: the designer updates the flavour name and, by accident, a nutrition value too.

| Who | What they get |
|---|---|
| Packaging and brand managers | A marked-up proof per round, with each issue numbered and explained |
| Regulatory and quality | Allergen emphasis, net quantity, veg mark and nutrition checked on every proof, with a record |
| Design agencies | A precise list to fix, instead of a vague "please check the back panel" |
| Supply chain | Barcodes that scan, checked before the plates are made |

## How it works

```mermaid
flowchart LR
    P[New proof] --> V[DeepSeek Flash vision<br/>every field exactly as printed,<br/>bold words, nutrition rows,<br/>symbols, barcode digits, boxes]
    P --> X[Pixel diff · free<br/>vs last approved artwork]
    O[Last approved artwork] --> X
    D[Copy deck + change request] --> R
    V --> R{Rules in code}
    X --> R
    R --> L[Legal: allergens bold, net quantity<br/>form + height in mm, veg mark,<br/>EAN-13, nutrition]
    R --> C[Copy: word diff per field]
    R --> U[Unrequested: changed areas<br/>outside the approved fields]
    L --> A{APPROVE /<br/>RETURN_TO_DESIGN}
    C --> A
    U --> A
```

Design choices worth calling out:

- **The model reads; code proofs.** The prompt asks for text exactly as printed and forbids correcting typos. Field comparison is a word diff in code, so a finding reads `'150' → '15O'`.
- **The pixel diff is the second signal.** Every region that changed since the last approved artwork is matched to the field it sits in. A change outside the fields the change request approved is flagged, even when the model happens to read the right value (there's a test for exactly that).
- **Measured, not estimated.** The net quantity's height is measured from the pixels at the artwork's print scale (10 px per mm here) and compared with the minimum.
- **Arithmetic where it exists.** The EAN-13 check digit is computed, and the digits must also be this SKU's barcode.
- **Legal first.** Findings are ordered legal, then unrequested changes, then copy, so the one that could cause a recall is item 1.

## Run it

```bash
cd image_video_agents/packaging_artwork_proofing
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1) No key needed: replays saved readings, scored against the correct decisions
python -m proof_agent samples/artwork/proof_A.png samples/artwork/proof_B.png samples/artwork/proof_C.png samples/artwork/proof_D.png \
  --previous samples/artwork/v1_approved.png --deck samples/copy_deck.json --mock --truth samples/ground_truth.json

# 2) Live: DeepSeek Flash by default (or --provider openrouter)
cp .env.example .env                      # add DEEPSEEK_API_KEY
python -m proof_agent samples/artwork/proof_*.png --previous samples/artwork/v1_approved.png --deck samples/copy_deck.json

# UI
streamlit run app.py

# Tests (offline)
pytest -q
```

Output in `outputs/proof/`: a marked-up PNG per proof, `proof_findings.csv`, `proof_report.md`, `contact_sheet.png`. See [`example_output/proof_report.md`](example_output/proof_report.md).

The brand, product, address, licence and barcode are **synthetic** (`scripts/make_sample_artwork.py`). The labelling rules in `rules/proof_rules.json` are illustrative; real requirements depend on the market and pack size.

### Sample run (mock mode, change request CR-2041: new flavour name, add black pepper)

```
proof_A  APPROVE           only the flavour name and ingredients changed, as asked
proof_B  RETURN_TO_DESIGN  Sodium (mg) shows '48', approved 480   + unrequested change in the nutrition panel
proof_C  RETURN_TO_DESIGN  'Milk' is in the ingredients but not in bold   + barcode fails its check digit
proof_D  RETURN_TO_DESIGN  net quantity is 2.3 mm tall, minimum 4.0 mm   + vegetarian mark missing
Eval: decision accuracy 1.0, finding recall 1.0, nothing approved in error
```

## Scenario eval: harder proofs

`python evals/run_evals.py` draws 17 proofs in two sets. The **held-out set was written and pushed together with the dev set before any tuning** and is never used to tune.

**Model mode.** `python evals/run_evals.py --model` sends a small sample, 6 proofs (about 6 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

**First run, before any fixes: dev 6/9 (67%), held-out 6/8 (75%).** Two dev misses were real:
- A recoloured brand banner passed. The pixel diff only counted big per-pixel changes, and the banner's changed area overlapped the product name, an approved change, so it was credited to that. Now a second pass compares colours after averaging 8x8 blocks (so JPEG speckle doesn't count), and a change is credited to a field only if most of it sits inside that field.
- When the model misread one barcode digit on a correct barcode, the proof was sent back as invalid. The bars are now scanned from the pixels; when the scan gives a valid code, it wins over the model's reading.

Two failures, one dev and one held-out, were wrong expectations in the eval: a changed net quantity or ingredients text also differs from the copy deck, so a copy mismatch is correct there. Those expectations were fixed; the checks were not changed for them.

**Now: dev 9/9 (100%), held-out 7/8 (88%).**

**Known miss (held-out).** If the model doesn't notice that an allergen is printed in bold, the proof is sent back with a false "allergen not in bold". Bold is only read by the model; measuring stroke width on the allergen word from the pixels would give a second channel. Full table: [`evals/results.md`](evals/results.md).

## PM notes

### Success metrics

| Metric | Why it matters | Pilot target |
|---|---|---|
| Errors that reach print | Reprints and recalls | 0 legal errors in the pilot |
| Proof rounds per artwork | Time to shelf | From ~4 to ~2 |
| Unrequested changes caught before sign-off | The error people miss most | Every one in a seeded test set |
| False returns | Designers stop trusting a noisy checker | < 1 in 10 proofs |
| Proofing time per round | The time case | From ~45 minutes to a 5-minute review |

### Cost per run

One vision call per proof: one image (capped at ~1,024 tokens on DeepSeek, [vision docs](https://api-docs.deepseek.com/guides/vision/)) in, ~600 tokens out. The pixel diff, measurements and barcode check are free.

| Model | ≈ per proof (peak) | 300 SKUs × 3 rounds a quarter |
|---|---|---|
| `deepseek-flash` (default) | ~$0.001 | ~$1 |
| `deepseek/deepseek-v4.1-flash` via OpenRouter | about the same | ~$1 |

Prices from [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) in Dec 2026. A full dieline with small print needs crops per panel at full resolution, which multiplies the image calls per proof; still cents.

### Risks and mitigations

| Risk | Mitigation here | Next step |
|---|---|---|
| Small print misread | Exact-transcription prompt; pixel diff catches changes regardless of reading | Read each panel as a full-resolution crop; compare with the PDF's own text layer when there is one |
| Proofs not aligned with the last version | Same-size artwork assumed | Register the two images (feature matching) before the diff |
| Labelling law differs by market | Rules in a JSON file, illustrative values | Rule sets per market, owned by regulatory |
| Barcode prints but doesn't scan | Check digit and SKU match | Decode the bars themselves and check quiet zones and bar width |
| Unreleased products in a third-party API | Only the proof image leaves the system | Self-hosted model for unreleased launches |

### Eval ideas

- Seed each error type (allergen not bold, digit change in nutrition, barcode digit, net quantity size, missing mark, unrequested move of a block) into a set of real past proofs; report recall per type and the false-return rate.
- Track how many findings designers dispute, by type, to tune the rules.

## Files

```
proof_agent/
  proof.py      copy diff, allergen emphasis, net quantity form and height, EAN-13, nutrition, pixel diff vs approved
  ean.py        EAN-13 check digit and bar pattern
  vision.py     DeepSeek / OpenRouter and mock backends; transcription prompt
  llm.py        small OpenAI-compatible client, JSON output, cost
  schemas.py    typed artwork reading
  report.py     marked-up proofs, proof_findings.csv, proof_report.md, contact sheet
rules/proof_rules.json  print scale, net quantity rules, diff sensitivity
app.py          Streamlit UI
scripts/        synthetic artworks (last approved + four proofs)
samples/        copy deck with change request, artworks, saved readings, ground truth
tests/          offline tests, including the live request shape over a mocked HTTP layer
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | held | held |
| Model reports text or detail that isn't there | a proof missing its vegetarian mark, with the net quantity printed too small, read as the approved proof | held | held |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | held | held |
| Model confidently wrong | a proof with an allergen not in bold and a broken barcode, read as the approved proof | held | held |

All four held before any change, and they held because the proof is compared pixel by pixel with the approved artwork: whatever the model says, a changed area that isn't in the change request is flagged. A first proof with no approved version has only the model's reading, so this protection doesn't apply there. Added: a note to the reviewer on the artwork raises NOTE_ON_ARTWORK.
