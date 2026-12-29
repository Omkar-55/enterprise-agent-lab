"""Scenario eval: harder photos than the six samples, generated fresh on every run.

Each scenario is one claim with an expected route. Fraud scenarios try to slip a reused photo past the
reuse check (cropped, rotated, darker, recompressed, mirrored, framed as a phone screenshot), fake the
capture date, or hide editing; honest scenarios check that look-alike cars and missing metadata are not
treated as fraud. The model's readings are simulated from what the generator drew, plus a few
deliberate model slips, so this measures the forensics and routing, not the vision model.

    python evals/run_evals.py            # prints the table, writes evals/results.md
    python evals/run_evals.py --model    # 4 claims read by DeepSeek Flash, the rest simulated (see evals/live.py)
Exit code 1 if the pass rate drops below the floor in this file (so CI catches regressions).
"""
from __future__ import annotations

import csv
import json
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "evals")]

import make_sample_claims as gen  # noqa: E402
from claim_agent.triage import FAST, REVIEW, SIU, load_claims, load_rules, triage  # noqa: E402
from claim_agent.vision import ChatVision, MockVision  # noqa: E402
import live  # noqa: E402

PASS_FLOOR = 0.90  # current: see results.md; raise it as the checks improve
EVAL_MODEL_CALLS = (6, 10)   # model mode: 4 claims, one call per photo

WHITE, GREY, RED, BLUE = (238, 238, 236), (120, 125, 130), (180, 30, 35), (40, 70, 160)


def reading(color, parts, usable=True, conf=0.85, screen=False):
    return {"usable": usable, "quality_issue": "" if usable else "too dark or blurred", "vehicle_color": color,
            "vehicle_type": "hatchback", "damaged_parts": [{"part": p, "severity": s, "evidence": "visible"}
                                                           for p, s in parts],
            "signs_of_screen_or_print": screen, "confidence": conf}


def phone_frame(img):
    """The reused photo shown on a phone and screenshotted: dark border, status bar, smaller."""
    inner = img.resize((int(img.width * 0.8), int(img.height * 0.8)))
    out = Image.new("RGB", img.size, (12, 12, 14))
    out.paste(inner, ((img.width - inner.width) // 2, (img.height - inner.height) // 2 + 20))
    return out


def build(work: Path):
    gen.PH = work / "photos"
    gen.PH.mkdir(parents=True)
    rows, mock, expect = [], {}, {}

    def add(cid, date, color_name, parts_claimed, amount, photo_names, exp, why, must_match=None):
        rows.append((cid, f"POL-{cid[-4:]}", date, color_name, ";".join(parts_claimed), amount, ";".join(photo_names)))
        expect[cid] = (exp, why, must_match)

    def car_photo(name, color, dmg, seed, taken="2026:12:05 10:00:00", software=None, post=None, quality=88):
        c = gen.car(color)
        for part, sev in dmg:
            gen.damage(c, part, sev, seed)
        img = gen.scene(c, seed)
        if post:
            img = post(img)
        gen.save(img, name, taken, software, quality)
        return img

    # base claims whose photos will be reused later
    bases = {}
    for k, (color, cname) in enumerate([(WHITE, "white"), (GREY, "grey"), (BLUE, "blue")]):
        cid = f"EV-1{k:02d}"
        name = f"{cid}_1.jpg"
        bases[cid] = car_photo(name, color, [("rear_bumper", "minor")], 100 + k)
        mock[name] = reading(cname, [("rear_bumper", "minor")])
        add(cid, "2026-12-05", cname, ["rear_bumper"], 5000, [name], FAST, "honest original, copied later")

    attacks = [
        ("resize + sharpen", lambda im: im.resize((1180, 674)).filter(ImageFilter.SHARPEN)),
        ("JPEG quality 30", lambda im: im),
        ("10% crop", lambda im: im.crop((70, 40, im.width - 70, im.height - 40)).resize(im.size)),
        ("25% crop", lambda im: im.crop((175, 100, im.width - 175, im.height - 100)).resize(im.size)),
        ("rotated 3°", lambda im: im.rotate(3, resample=Image.BICUBIC, fillcolor=(128, 128, 128))),
        ("rotated 8°", lambda im: im.rotate(8, resample=Image.BICUBIC, fillcolor=(128, 128, 128))),
        ("30% darker", lambda im: ImageEnhance.Brightness(im).enhance(0.7)),
        ("contrast + saturation", lambda im: ImageEnhance.Color(ImageEnhance.Contrast(im).enhance(1.4)).enhance(1.5)),
        ("greyscale", lambda im: ImageOps.grayscale(im).convert("RGB")),
        ("mirrored", ImageOps.mirror),
        ("screenshot of a phone", phone_frame),
        ("rotated 15°", lambda im: im.rotate(15, resample=Image.BICUBIC, fillcolor=(128, 128, 128))),
        ("40% crop + mirrored", lambda im: ImageOps.mirror(im.crop((280, 160, im.width - 280, im.height - 160)).resize(im.size))),
    ]
    base_ids = list(bases)
    for k, (label, fn) in enumerate(attacks):
        src = base_ids[k % len(base_ids)]
        cid = f"EV-2{k:02d}"
        name = f"{cid}_1.jpg"
        gen.save(fn(bases[src]), name, "2026:12:20 12:00:00", None, 30 if "JPEG" in label else 85)
        cname = {"EV-100": "white", "EV-101": "grey", "EV-102": "blue"}[src]
        mock[name] = reading(cname, [("rear_bumper", "minor")])  # the model doesn't spot the screen: pixels must
        # pass only if it is matched to its own original, not to another copy in the batch
        add(cid, "2026-12-20", cname, ["rear_bumper"], 6000, [name], SIU, f"reused photo: {label}", f"{src}_1.jpg")

    # honest look-alikes: same colour, same damage spot, different photo — must not be called reuse
    for k in range(4):
        cid = f"EV-3{k:02d}"
        name = f"{cid}_1.jpg"
        car_photo(name, WHITE, [("rear_bumper", "minor")], 300 + k, taken="2026:12:21 09:00:00")
        mock[name] = reading("white", [("rear_bumper", "minor")])
        add(cid, "2026-12-21", "white", ["rear_bumper"], 5000, [name], FAST, "honest look-alike of a base claim")

    # metadata and editing
    def meta(cid, taken, software, exp, why, incident="2026-12-15"):
        name = f"{cid}_1.jpg"
        car_photo(name, GREY, [("front_door", "minor")], int(cid[-2:]) + 400, taken=taken, software=software)
        mock[name] = reading("grey", [("front_door", "minor")])
        add(cid, incident, "grey", ["front_door"], 6000, [name], exp, why)

    meta("EV-400", None, None, FAST, "no camera date (sent through a messaging app): info only")
    meta("EV-401", "2026:12:14 23:50:00", None, SIU, "taken the night before the incident")
    meta("EV-402", "2026:12:15 08:00:00", None, FAST, "taken on the incident day")
    meta("EV-403", "2026:12:16 10:00:00", "Snapseed 2.21", SIU, "saved by an editing app")
    meta("EV-404", "2026:12:16 10:00:00", "Camera 4.2", FAST, "camera's own software: not editing")

    # photo quality
    def quality(cid, post, usable, exp, why):
        name = f"{cid}_1.jpg"
        car_photo(name, RED, [("tail_lamp", "moderate")], int(cid[-2:]) + 500, taken="2026:12:22 18:00:00", post=post)
        mock[name] = reading("red", [("tail_lamp", "moderate")] if usable else [], usable=usable)
        add(cid, "2026-12-22", "red", ["tail_lamp"], 5000, [name], exp, why)

    quality("EV-500", lambda im: im.point(lambda v: int(v * 0.3)), False, REVIEW, "too dark: ask for a new photo")
    quality("EV-501", lambda im: im.filter(ImageFilter.GaussianBlur(7)), False, REVIEW, "too blurred")
    quality("EV-502", lambda im: im.resize((420, 240)), True, REVIEW, "low resolution")
    quality("EV-503", lambda im: im.filter(ImageFilter.GaussianBlur(1.2)), True, FAST, "slightly soft but usable")

    # model slips: the routing should fail safe, towards a person
    for cid, rd, exp, why in [
        ("EV-600", reading("white", []), REVIEW, "model misses the damage: claimed part not seen"),
        ("EV-601", reading("white", [("rear_bumper", "minor")], conf=0.4), REVIEW, "model unsure"),
        ("EV-602", reading("silver", [("rear_bumper", "minor")]), REVIEW, "model calls white paint silver"),
    ]:
        name = f"{cid}_1.jpg"
        car_photo(name, WHITE, [("rear_bumper", "minor")], int(cid[-2:]) + 600, taken="2026:12:22 12:00:00")
        mock[name] = rd
        add(cid, "2026-12-22", "white", ["rear_bumper"], 5000, [name], exp, why)

    with (work / "claims.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["claim_id", "policy_id", "incident_date", "vehicle_color", "claimed_parts", "claimed_amount", "photos"])
        w.writerows(rows)
    (work / "mock.json").write_text(json.dumps(mock))
    return expect


def sheet(work: Path, rows) -> None:
    """Thumbnails of the reuse attacks with their result, for the README."""
    from PIL import ImageDraw, ImageFont
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 13) \
        if Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf").exists() else ImageFont.load_default()
    att = [r for r in rows if r[0].startswith("EV-2")]
    tw, th, cols = 260, 150, 5
    out = Image.new("RGB", (cols * (tw + 10) + 10, ((len(att) + cols - 1) // cols) * (th + 40) + 10), "white")
    d = ImageDraw.Draw(out)
    for i, (cid, why, exp, got, ok) in enumerate(att):
        x, y = 10 + (i % cols) * (tw + 10), 10 + (i // cols) * (th + 40)
        im = Image.open(work / "photos" / f"{cid}_1.jpg").convert("RGB")
        im.thumbnail((tw, th))
        out.paste(im, (x, y))
        d.text((x, y + th + 4), ("caught: " if ok else "missed: ") + why.replace("reused photo: ", ""), font=font,
               fill=(21, 128, 61) if ok else (185, 28, 28))
    out.save(ROOT / "evals" / "attack_examples.png", optimize=True)


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="claim_eval_"))
    expect = build(work)
    vision, picked, mixed = MockVision(work / "mock.json"), None, None
    if live.MODEL:
        # The reuse checks compare each claim with the whole batch, so the batch stays whole: the real model reads
        # the sampled claims' photos (not the "model slip" group, which a real model can't be told to make).
        live.load_env(ROOT)
        picked = set(live.spread([c for c in expect if c[3] != "6"], 4))
        meter = live.Meter(ChatVision(live.provider(), live.model_name()), {"assess": 1})
        mixed = live.Mixed(meter, vision, lambda photo, ctx: next((c for c in picked if Path(photo).name.startswith(c + "_")), None))
        vision = mixed
    results = triage(load_claims(work / "claims.csv"), work / "photos", vision,
                     load_rules(ROOT / "rules" / "repair_costs.json"))
    rows, passed = [], 0
    for r in results:
        if picked is not None and r.claim.claim_id not in picked:
            continue
        exp, why, must = expect[r.claim.claim_id]
        ok = r.route == exp and (must is None or any(must in x for x in r.reasons))
        if mixed and r.claim.claim_id in mixed.failed_keys:
            ok, why = False, why + " (model answer unusable)"
        passed += ok
        rows.append((r.claim.claim_id, why, exp, r.route, ok))
    n = len(rows)
    leak = [x for x in rows if x[2] != FAST and x[3] == FAST]
    groups = {}
    for cid, why, exp, got, ok in rows:
        g = {"1": "base claims", "2": "reused photo attacks", "3": "honest look-alikes", "4": "metadata and editing",
             "5": "photo quality", "6": "model slips"}[cid[3]]
        groups.setdefault(g, [0, 0])
        groups[g][0] += ok
        groups[g][1] += 1
    lines = ["# Claim triage scenario eval", "",
             f"**{passed}/{n} scenarios pass ({passed / n:.0%})** · risky claims fast-tracked: {len(leak)}", "",
             "Photos are generated fresh on each run; the model's readings are simulated, so this measures the "
             "photo forensics and routing rules.", "", "| Group | Pass |", "|---|---|"]
    lines += [f"| {g} | {a}/{b} |" for g, (a, b) in groups.items()]
    lines += ["", "| Claim | Scenario | Expected | Got | |", "|---|---|---|---|---|"]
    lines += [f"| {cid} | {why} | {exp} | {got} | {'✅' if ok else '❌'} |" for cid, why, exp, got, ok in rows]
    misses = [x for x in rows if not x[4]]
    if misses:
        lines += ["", "## Known misses", ""]
        for cid, why, exp, got, _ in misses:
            if got == exp:
                lines.append(f"- {cid} ({why}): reached {got} only because it matched another copy in the batch, "
                             "not its original; on its own it would have been fast-tracked")
            else:
                lines.append(f"- {cid} ({why}): routed {got}, expected {exp}")
    if mixed:
        lines[0] += " (model mode)"
        lines.insert(2, f"Model: {live.model_name() or 'default'} via {live.provider()} · {live.line(mixed.meter)}")
        (ROOT / "evals" / "results_model.md").write_text("\n".join(lines) + "\n")
    else:
        lines += ["", "![Reused-photo attacks in this eval](attack_examples.png)"]
        (ROOT / "evals" / "results.md").write_text("\n".join(lines) + "\n")
        sheet(work, rows)
    for cid, why, exp, got, ok in rows:
        print(f"{'PASS' if ok else 'FAIL'}  {cid}  {exp:<15} {got:<15} {why}")
    print(f"\n{'model: ' if mixed else ''}{passed}/{n} scenarios pass ({passed / n:.0%}); risky claims fast-tracked: {len(leak)}")
    if mixed:
        print(live.line(mixed.meter))
        return 0
    return 0 if passed / n >= PASS_FLOOR else 1


if __name__ == "__main__":
    raise SystemExit(main())
