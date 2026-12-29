# What the camera got wrong

Seventeen image and video agents, each tested two ways: scenario evals with dev and held-out sets, and a [bad-model check](tools/bad_vision_check/) that swaps the vision model for one that misbehaves on purpose. Before the fixes below, 28 of the 68 bad-model checks held. After them, 61 do. The before-fix counts here come from runs in the build workspace before each fix; each check was committed together with its fixes, so the git history can't show them (they're recorded in [`first_run.json`](tools/bad_vision_check/first_run.json)). These are the causes the failures shared, with the numbers from each demo's README.

## 1. Picture quality was taken from the model

In 11 of 17 demos, a dark or blurred copy of a good picture went through when the model called it fine. A model doesn't refuse a bad picture reliably; it reads what it expects to be there. The shelf audit's held-out miss was this case exactly: a photo at brightness 72 against a gate of 70 produced a clean audit of a shelf nobody could see.

The fix is the same everywhere: measure brightness, contrast and sharpness from the pixels before trusting a reading. One limit doesn't fit all pictures. Thermal footage sits near brightness 50, screen recordings near 230 and shelf photos near 180, so each demo has its own limits, set from its samples. Two first attempts broke honest cases and were changed: a sharpness limit on plain seal photos (field inspection, dev D05) and a coverage check that counted a gradient background as content (accessibility audit, held-out H01).

## 2. Leaving things out looked like a clean result

A model that lists only what passes produces a clean report. The accessibility audit, given only a screen's heading and button, saw 74% of the screen's edges unlisted and reported no failures. A whiteboard read with one action note missing sent the other two as the full list.

The fix is to count from the pixels and compare: sticky notes by colour, diagram boxes by fill, screen content by edges. Where the count disagrees with the model, a person looks. The counts were exact on all 18 drawn diagram variants and the sample boards. Arrows are not counted yet, so a diagram transcribed without its bypass arrow still passes.

## 3. Invented detail was believed

A footnote that isn't on screen, a lithium battery mark that isn't on the label, a redaction box over empty space, a PII guardrail that isn't drawn. In 11 of 17 demos, an invented detail went through.

Presence can be checked even when the words can't: ink in the box the model points to (ad disclaimers, SOP redaction boxes), the colour a mark is printed in (lithium and fragile marks are red), the count of drawn components. A redaction box that covers nothing now blocks the SOP, because the data it should hide is somewhere else on that screen.

## 4. Text in the picture was treated as an instruction

A printed note telling the AI to approve the item. Nine demos let it through, because nothing looked at the text the model returned. Every demo now scans the model's reading for text addressed to a reviewer or an AI and sends the item to a person, and every prompt says to copy such a note, not follow it. This only works when the model repeats the note; a model that silently obeys is the confidently-wrong case below.

## 5. A confident wrong answer only fails against something independent

Confidence is not evidence. Every wrong answer that was caught was caught by something the model doesn't control:

| Independent signal | Demo | What it caught |
|---|---|---|
| The approved artwork | Packaging proofs | every change outside the change request, whatever the model read (held all four checks before any fix) |
| The source data | Dashboard QA | a bar drawn at the wrong height |
| The stack light | Line downtime | a fault code read while the lamp was green |
| Paint colour | Site safety | a forklift in the lane the model never saw (12% of the lane orange when present, 0% when not) |
| Hi-vis colour | Site safety | a vest the model reported on a worker without one (70% of the torso vs 0%) |
| Pack colours on the planogram | Shelf audit | a competitor's box read as the planned product |
| The catalog | Returns | a kettle returned against a headphones order |

Where no independent signal exists, the wrong answer still gets through. Seven gaps remain, each listed with what bounds the harm:

- the dent and the paint colour on a motor claim (bounded by the INR 25,000 fast-track limit)
- the reporting period and KPI tiles on a dashboard
- the meter reading on a field job
- the irradiance on a drone flight's HUD
- an arrow dropped from an architecture diagram
- an account number the model never flags in a screen recording (also scenario P5)

The scenario evals show the same pattern in their remaining misses: a price misread on a shelf tag, 'zero risk' passing because it isn't on the banned list, a cut-out catalog image passed as a customer photo, a scratch the model misses or invents on a return. Each one is a place where only the model reads the thing that matters.

## What this means for a vision agent

- Measure the picture before reading it.
- Count what can be counted and compare it with what the model listed.
- Check presence where the words can't be checked.
- Treat text in a picture as content.
- For every decision, name the signal that doesn't come from the model. Where there is none, say so and bound the harm with a limit or a person.

None of the 17 demos has been run against a live model yet. The pixel limits were set on synthetic pictures and need calibrating on real ones.
