# 🖼️ Image and video agents

Agents that read images and video the way an operations analyst would, then hand back something a business can use: a routed claims queue, a blocked report, a safety log. Each one runs end to end with **no API key** in mock mode, and live on **DeepSeek Flash** (vision), with OpenRouter or the Gemini API as alternatives. In every demo the model only reads the picture; the decision is made by rules in code that you can read, and checked against the pixels where it matters.

## Start with these three

Each runs in a minute with no API key, has a scenario eval with harder inputs than its samples, and holds all four checks against a [model that misbehaves on purpose](tools/bad_vision_check/report.md).

| Demo | Try it | Tested |
|---|---|---|
| [🦺 **Site safety check**](site_safety_video/): finds forklift near misses and PPE lapses in warehouse camera clips, zone by zone, with every head pixelated. Forklift paint and hi-vis colour are measured from the pixels, so a model that misses a forklift doesn't hide a near miss | `cd site_safety_video && pip install -r requirements.txt && python -m ppe_agent samples/clips/*.mp4 --mock` | eval **14/15**; misbehaving model **4/4** (was 0/4) |
| [🧾 **Packaging artwork proofing**](packaging_artwork_proofing/): stops packs going to print with an allergen not in bold, a barcode that won't scan or an edit nobody asked for, by comparing each proof with the copy deck and pixel by pixel with the approved artwork | `cd packaging_artwork_proofing && pip install -r requirements.txt && python -m proof_agent samples/artwork/proof_*.png --previous samples/artwork/v1_approved.png --deck samples/copy_deck.json --mock` | eval dev **9/9**, held-out **7/8**; misbehaving model **4/4** |
| [🎞️ **Video ad compliance**](video_ad_compliance/): checks every ad variant for banned claims, return figures without footnotes and small print that's too short or too small, with each disclaimer measured in the real frames | `cd video_ad_compliance && pip install -r requirements.txt && python -m ad_agent samples/ad_A.mp4 samples/ad_B.mp4 --mock` | eval **19/20**; misbehaving model **4/4** |

<p>
<img src="site_safety_video/example_output/contact_sheet.png" width="32%" alt="Site safety results">
<img src="packaging_artwork_proofing/example_output/contact_sheet.png" width="32%" alt="Packaging proof results">
<img src="video_ad_compliance/example_output/ad_A_issues.png" width="32%" alt="Video ad compliance issues">
</p>

How they were tested, and what still goes wrong: [What the camera got wrong](WHAT_THE_CAMERA_GOT_WRONG.md).

## All 17 demos

Tested: the scenario eval's score (dev and held-out where there are two sets), then how many of the four [misbehaving-model checks](tools/bad_vision_check/report.md) hold.

| Agent | Enterprise problem | What it produces | Live cost | Tested: eval · misbehaving model |
|---|---|---|---|---|
| [🎬 Process video → SOP](process_video_to_sop/) | Undocumented processes live in people's heads and Teams recordings; screenshots in wikis leak account numbers | Step-by-step SOP with timestamps, screenshots, **PII blurred**, quality score, open questions, eval vs a golden SOP | ~$0.02 per 5-min recording | 8/9 · 3/4 |
| [🛍️ Catalog image agent](catalog_image_agent/) | Marketplace listings get suppressed for image rule breaks; wrong images get linked to SKUs; alt text is missing | PASS / AUTO_FIXED / NEEDS_HUMAN per SKU, free auto-fixes, alt text + titles + bullets, review queue CSV | ~$0.0007 per SKU | 8/8, 8/8 · 4/4 |
| [🛒 Shelf audit agent](shelf_audit_agent/) | Field teams check shelves against the planogram by hand; empty slots and wrong price tags cost sales for days | Out-of-stocks, short facings, wrong tags and competitor products per bay; prioritised store tasks; area roll-up | ~$0.0012 per bay photo | 8/8, 6/8 · 4/4 |
| [🚗 Claim photo triage](claim_photo_triage/) | Small honest motor claims wait in the same queue as suspicious ones | Fast-track / adjuster review / SIU per claim, with photo reuse, pre-incident photos and edits caught by code, tariff estimate, adjuster notes | ~$0.0007 per photo | 30/32 · 2/4 |
| [🎞️ Video ad compliance](video_ad_compliance/) | Every ad variant needs a compliance review, and small print is the easiest thing to miss | PASS / FIX_REQUIRED with timestamps: banned claims, return figures without footnotes, disclaimer too short or too small, platform spec, end card | ~$0.005 per 15 s ad | 19/20 · 4/4 |
| [🔧 Field inspection checker](field_inspection_checker/) | Field job photos are checked days late: missing shots mean repeat visits, wrong readings reach billing | ACCEPT / RETURN_TO_TECH / AUDIT per job: required shots, reading and serial vs the job sheet, EXIF GPS geofence and time window, reused photos | ~$0.002 per job | 8/8, 6/8 · 3/4 |
| [♿ UI accessibility audit](ui_accessibility_audit/) | Accessibility audits come late and cover few screens | WCAG 2.2 failures per screenshot: contrast measured from pixels, tap sizes, placeholder-only labels, colour-only states, each with a fix | ~$0.0015 per screen | 9/9, 8/8 · 4/4 |
| [🏗️ Architecture diagram reviewer](architecture_diagram_reviewer/) | Review boards see the same design issues in every slide-deck diagram, now including customer data sent to LLMs | Diagram read into a typed graph, redrawn as Mermaid; risk register for public data stores, HTTP across zones, no auth, PII to third-party models, single points of failure, no monitoring | ~$0.0013 per diagram | 8/8, 6/8 · 3/4 |
| [📦 Returns photo grader](returns_grading_agent/) | Returns wait for the warehouse to be refunded and graded by eye; some photos are our own catalog image or a different product | AUTO_REFUND / REFUND_ON_RECEIPT / HUMAN_REVIEW / HOLD per return, grade A-D, restocking fee, restock / open-box / refurbish / liquidate, carrier claim on transit damage | ~$0.0007 per photo | 24/28 · 4/4 |
| [🏷️ Parcel label checker](parcel_label_checker/) | Swapped labels, misprinted tracking numbers, wrong weights and missing lithium marks are found after pickup, when they are expensive | DISPATCH / RELABEL / HOLD per parcel before pickup: S10 check digit, label vs manifest, swaps named across the batch, weight vs scale, safety marks, smudge check on pixels; dock checklist | ~$0.0007 per parcel | 28/29 · 4/4 |
| [📊 Dashboard screenshot QA](dashboard_qa_agent/) | Leadership dashboards go out with last week's data, a filter left on, a % format bug or a typed-over label | SEND / FIX / BLOCK per screenshot: every tile and bar label vs the source, bar heights measured from pixels, stale refresh and filter causes explained, release note | ~$0.0007 per screenshot | 27/29 · 3/4 |
| [🗒️ Whiteboard to action items](whiteboard_actions_agent/) | Meeting actions stay on sticky notes: no owner, ambiguous initials, dates on holidays, duplicates | Every note read (pixel count flags any the model skipped), actions with owner from the team list and a working-day date, duplicates merged, questions for the room, ticket import CSV | ~$0.0015 per board | 9/9, 6/8 · 4/4 |
| [🦺 Site safety check](site_safety_video/) | Camera footage sees PPE lapses and forklift near misses that nobody reviews | CLEAR / COACHING / INCIDENT per clip: zones per camera, people tracked frame to frame, hi-vis cross-checked on pixels, one-frame misreads dropped, near misses from the first frame, heads pixelated in every snapshot | ~$0.025 per minute of footage | 14/15 · 4/4 |
| [🧾 Packaging artwork proofing](packaging_artwork_proofing/) | Packs go to print with an allergen not in bold, a barcode that won't scan, or an edit nobody asked for | APPROVE / RETURN_TO_DESIGN per proof: word diff vs the copy deck, allergen emphasis, net quantity form and measured height, veg mark, EAN-13, and a pixel diff vs the last approved artwork that catches unrequested changes; marked-up proofs | ~$0.001 per proof | 9/9, 7/8 · 4/4 |
| [🏭 Packing-line downtime](line_downtime_agent/) | Plants know the shift's output but not why it fell short; minor stops never get logged | Counts cartons at the photo-eye on every frame, finds each stop, decides jam / starved / breakdown / planned / short stop from belt motion, stack light and stuck cartons; the model reads the HMI and fault code, and disagreements go to review. OEE, slow running, ticket drafts | ~$0.0007 per stop | 20/21 · 4/4 |
| [☀️ Solar thermal inspection](solar_drone_inspection/) | Thermal drone video of a solar farm takes hours to review, and flights in weak sun give false comfort | Stitches the flight into one temperature map (median per point removes glare), finds each panel by row and position, flags hot cells, failed bypass diodes and offline panels or strings against neighbours; the model reads the HUD irradiance and gives a second opinion per finding | ~$0.0003 per finding | 9/9, 7/8 · 3/4 |
| [🎬 Webinar publish check](webinar_publish_check/) | Webinar recordings sit unpublished because someone must scrub them for internal slides, pop-ups and attendee names | Finds every slide and pop-up from pixels, reads each slide once, cuts slides marked internal or confidential (model reading plus a pixel band check) and notifications, crops out the chat, writes chapters on the edited timeline and renders the publish-ready video | ~$0.0004 per slide | 9/9, 6/8 · 4/4 |

## Shared pattern

```mermaid
flowchart LR
    I[Image or video] --> M[Multimodal model<br/>typed JSON only]
    I --> D[Deterministic checks<br/>ffmpeg · Pillow]
    M --> G{Quality gates<br/>in code}
    D --> G
    G -->|safe| A[Auto-publish / auto-fix]
    G -->|unsure| H[Human review queue<br/>with the reason]
```

1. **The model drafts, code decides.** Every model output is pydantic-validated JSON. Publishing decisions come from explicit checks, not from how confident the model sounds.
2. **Ground every claim in pixels.** SOP steps are tied to real frames; catalog colour calls and shelf out-of-stocks need the model and the measured pixels to agree.
3. **Cheapest thing that works first.** Free deterministic checks and fixes before any model call; video goes in as key frames, not every frame; DeepSeek Flash by default, bigger models only where an eval says they pay off.
4. **Every demo ships with an eval and a cost line**, so the product conversation is about measured precision, recall and cost per run.

## Quick start

```bash
cd image_video_agents/process_video_to_sop && pip install -r requirements.txt
python -m sop_agent samples/invoice_approval.mp4 --mock --golden samples/invoice_approval.golden.json

cd ../catalog_image_agent && pip install -r requirements.txt
python -m catalog_agent samples/skus.csv --images samples/images --mock

cd ../shelf_audit_agent && pip install -r requirements.txt
python -m shelf_agent samples/photos --mock --truth samples/ground_truth.json

cd ../claim_photo_triage && pip install -r requirements.txt
python -m claim_agent samples/claims.csv --photos samples/photos --mock --truth samples/ground_truth.json

cd ../video_ad_compliance && pip install -r requirements.txt
python -m ad_agent samples/ad_A.mp4 samples/ad_B.mp4 --mock --truth samples/ground_truth.json

cd ../field_inspection_checker && pip install -r requirements.txt
python -m inspect_agent samples/jobs.csv --photos samples/photos --mock --truth samples/ground_truth.json

cd ../ui_accessibility_audit && pip install -r requirements.txt
python -m a11y_agent samples/signin_A.png samples/signin_B.png --mock --truth samples/ground_truth.json

cd ../architecture_diagram_reviewer && pip install -r requirements.txt
python -m arch_agent samples/loan_assistant_A.png samples/loan_assistant_B.png --mock --truth samples/ground_truth.json

cd ../returns_grading_agent && pip install -r requirements.txt
python -m returns_agent samples/returns.csv --photos samples/photos --mock --truth samples/ground_truth.json

cd ../parcel_label_checker && pip install -r requirements.txt
python -m label_agent samples/manifest.csv --photos samples/photos --mock --truth samples/ground_truth.json

cd ../dashboard_qa_agent && pip install -r requirements.txt
python -m dash_agent samples/dashboards.csv --screens samples/screens --mock --truth samples/ground_truth.json

cd ../whiteboard_actions_agent && pip install -r requirements.txt
python -m board_agent samples/retro_board.jpg --team samples/team.csv --meeting-date 2026-12-22 --mock --truth samples/ground_truth.json

cd ../site_safety_video && pip install -r requirements.txt
python -m ppe_agent samples/clips/dock_cam_A.mp4 samples/clips/dock_cam_B.mp4 samples/clips/dock_cam_C.mp4 --mock --truth samples/ground_truth.json

cd ../packaging_artwork_proofing && pip install -r requirements.txt
python -m proof_agent samples/artwork/proof_A.png samples/artwork/proof_B.png samples/artwork/proof_C.png samples/artwork/proof_D.png --previous samples/artwork/v1_approved.png --deck samples/copy_deck.json --mock --truth samples/ground_truth.json

cd ../line_downtime_agent && pip install -r requirements.txt
python -m line_agent samples/clips/line3_cam_A.mp4 samples/clips/line3_cam_B.mp4 samples/clips/line3_cam_C.mp4 --mock --truth samples/ground_truth.json

cd ../solar_drone_inspection && pip install -r requirements.txt
python -m pv_agent samples/flights/flight_01.mp4 samples/flights/flight_02.mp4 samples/flights/flight_03.mp4 --mock --truth samples/ground_truth.json

cd ../webinar_publish_check && pip install -r requirements.txt
python -m webinar_agent samples/webinars/webinar_01.mp4 samples/webinars/webinar_02.mp4 --mock --truth samples/ground_truth.json
```

Needs Python 3.10+ and `ffmpeg` (for the video agents). For live runs, put `DEEPSEEK_API_KEY` (or `OPENROUTER_API_KEY`) in each demo's `.env`.

None of these demos has been run against a live model yet: the build sandbox cannot reach the model APIs. Each one is tested offline, including the exact request it sends.

## Tested with a model that misbehaves

A fake vision model calls dark photos fine, invents text, obeys notes printed in the picture and is confidently wrong; each demo's own code runs on what it says. **28 of 68 checks held before the fixes, 61 do now**, and the seven that still get through are listed with what bounds the harm. The before-fix figures come from runs in the build workspace before each fix; each check was committed together with its fixes, so the git history can't show them. They're recorded in [`first_run.json`](tools/bad_vision_check/first_run.json). `python tools/bad_vision_check/check.py` runs it (no key needed); [What the camera got wrong](WHAT_THE_CAMERA_GOT_WRONG.md) explains the shared causes, and [the report](tools/bad_vision_check/report.md) has the table.

## Run the evals against the real model

Every demo's scenario eval simulates the vision model by default, so it measures the code around the model. Each also has a model mode that sends a small sample of the same images (or video frames) to DeepSeek Flash through the demo's own client and scores the answers with the same checks:

```bash
python tools/run_model_evals.py             # all 17 demos: about 160 model calls, about 205 images
python tools/run_model_evals.py --standin   # same run against a local stand-in model: no key, no spend
python tools/run_model_evals.py -k solar    # one demo (or: cd solar_drone_inspection && python evals/run_evals.py --model)
```

The key comes from `DEEPSEEK_API_KEY` (in the environment or each demo's `.env`); `LLM_PROVIDER=openrouter` with `OPENROUTER_API_KEY` works too. `EVAL_SAMPLE=N` changes each eval's sample and `--all` sends every case. Each eval prints one summary line (calls, images, unusable answers, cost) and writes `evals/results_model.md`. A model answer that isn't JSON, has the wrong shape, errors or times out counts as a miss and the run carries on; `python -m pytest -q tools/test_model_mode.py` checks exactly that for every demo against the stand-in. The repo-wide live run at `tools/live_run/live_run.py` picks these up too.

All sample data (the invoice-approval recording, the product catalog, the store shelf photos, the motor claims, the video ads, the field jobs, the app screens, the architecture diagrams, the product returns, the parcel labels, the sales dashboards, the retro board, the warehouse camera clips, the snack pack artwork) is synthetic and generated by scripts in each folder.
