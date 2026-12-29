"""Scenario eval: 29 parcels harder than the eight samples, generated on every run, checked as one batch.

Typos and transpositions in tracking numbers, a three-way label swap, name and pincode written
differently on the label, weights at the edge of tolerance, missing handling marks, and photos taken in
dim light, with motion blur, glare across the barcode, or at an angle. The model's reading is simulated
from what was printed, so this measures the label rules and the pixel check, not the vision model.

    python evals/run_evals.py            # prints the table, writes evals/results.md
    python evals/run_evals.py --model    # 4 labels read by DeepSeek Flash, the rest simulated (see evals/live.py)
Exit code 1 if the pass rate drops below the floor in this file.
"""
from __future__ import annotations

import csv
import json
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "evals")]

import make_sample_labels as gen  # noqa: E402
from label_agent.checks import s10_check_digit  # noqa: E402
from label_agent.dispatch import DISPATCH, HOLD, RELABEL, check_batch, load_manifest, load_rules  # noqa: E402
from label_agent.vision import ChatVision, MockVision  # noqa: E402
import live  # noqa: E402

PASS_FLOOR = 0.90
EVAL_MODEL_CALLS = (4, 4)   # model mode, default sample

FIRST = ["Aarav", "Diya", "Ishaan", "Kavya", "Arjun", "Nisha", "Vikram", "Tara", "Rahul", "Zoya", "Karan", "Leela",
         "Manav", "Pooja", "Samir", "Ritika", "Yash", "Anaya", "Dhruv", "Mira", "Neel", "Sia", "Om", "Jiya", "Veer",
         "Lavanya", "Vikram", "Harsh", "Anjali"]
LAST = ["Menon", "Bose", "Kulkarni", "Reddy", "Nair", "Sethi", "Pillai", "Desai", "Chawla", "Ahmed", "Gill",
        "Joshi", "Rao", "Shetty", "Kapoor", "Das", "Mehra", "Iyer", "Sen", "Varma", "Patil", "Khanna", "Bhat",
        "Saxena", "Dutta", "Ghosh", "Kumar", "Bajaj", "Mathur"]
CITIES = [("Bengaluru", "5600"), ("Mumbai", "4000"), ("Pune", "4110"), ("Hyderabad", "5000"), ("Chennai", "6000"),
          ("Delhi", "1100"), ("Kolkata", "7000")]


def glare(img):
    """A bright reflection across the lower half of the label: the barcode washes out."""
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).ellipse((240, 470, 760, 700), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(30))
    return Image.composite(Image.new("RGB", img.size, (252, 252, 250)), img, m)


def corner_glare(img):
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).ellipse((600, 180, 780, 300), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(20))
    return Image.composite(Image.new("RGB", img.size, (252, 252, 250)), img, m)


def motion(img):
    return img.filter(ImageFilter.BoxBlur(6))


def build(work: Path):
    (work / "photos").mkdir(parents=True)
    parcels, labels, expect, reads = [], {}, {}, {}

    def parcel(i, **kw):
        city, pre = CITIES[i % len(CITIES)]
        serial = f"5{i:07d}"
        p = dict(parcel_id=f"PX-{i:02d}", order_id=f"ORD-8{i:03d}", name=f"{FIRST[i]} {LAST[i]}",
                 street=f"{10 + i} Station Road", city=city, pincode=f"{pre}{10 + i:02d}", serial=serial,
                 contents="cotton towels", lithium=False, fragile=False, scale_kg=round(0.5 + i * 0.11, 2))
        p.update(kw)
        p["awb"] = gen.awb(p["serial"])
        parcels.append(p)
        return p

    def label_of(p, **over):
        lp = dict(p, label_kg=p["scale_kg"],
                  marks=(["lithium_battery"] if p["lithium"] else []) + (["fragile"] if p["fragile"] else []))
        lp.update(over)
        return lp

    def case(p, exp, why, post=None, lp=None, read=None):
        lp = lp or label_of(p)
        labels[p["parcel_id"]] = (lp, post)
        expect[p["parcel_id"]] = (exp, why)
        reads[p["parcel_id"]] = read or {}

    def bad_check(serial):
        return "SX" + serial + str((s10_check_digit(serial) + 4) % 10) + "IN"

    def swap_digits(awb, i):
        d = list(awb)
        d[i], d[i + 1] = d[i + 1], d[i]
        return "".join(d)

    p = parcel(0); case(p, DISPATCH, "clean label")
    p = parcel(1); case(p, RELABEL, "wrong check digit", lp=label_of(p, awb=bad_check(p["serial"])))
    p = parcel(2); case(p, RELABEL, "two tracking digits transposed", lp=label_of(p, awb=swap_digits(p["awb"], 8)))
    p = parcel(3); case(p, RELABEL, "letter O printed for a zero", lp=label_of(p, awb=p["awb"][:5] + "O" + p["awb"][6:]))
    a, b, c = parcel(4), parcel(5), parcel(6)  # three labels rotated at the packing bench
    case(a, HOLD, "three-way swap (gets 5's label)", lp=label_of(b))
    case(b, HOLD, "three-way swap (gets 6's label)", lp=label_of(c))
    case(c, HOLD, "three-way swap (gets 4's label)", lp=label_of(a))
    p = parcel(7); case(p, DISPATCH, "name in capitals on the label", lp=label_of(p, name=p["name"].upper()))
    p = parcel(8); case(p, DISPATCH, "name as initial and surname", lp=label_of(p, name=f"{p['name'][0]}. {p['name'].split()[1]}"))
    p = parcel(9); case(p, DISPATCH, "pincode printed with a space", lp=label_of(p, pincode=p["pincode"][:3] + " " + p["pincode"][3:]))
    p = parcel(10); case(p, HOLD, "pincode one digit off", lp=label_of(p, pincode=p["pincode"][:5] + str((int(p["pincode"][5]) + 1) % 10)))
    p = parcel(11); case(p, DISPATCH, "weight 5% over (inside tolerance)", lp=label_of(p, label_kg=round(p["scale_kg"] * 1.05, 2)))
    p = parcel(12); case(p, RELABEL, "weight 20% under", lp=label_of(p, label_kg=round(p["scale_kg"] * 0.8, 2)))
    p = parcel(13, scale_kg=0.12); case(p, DISPATCH, "small parcel, 60 g off (inside the 100 g floor)", lp=label_of(p, label_kg=0.18))
    p = parcel(14, lithium=True, contents="power bank (lithium battery)"); case(p, DISPATCH, "lithium battery, mark present")
    p = parcel(15, fragile=True, contents="glass vase"); case(p, RELABEL, "fragile, no mark", lp=label_of(p, marks=[]))
    p = parcel(16, lithium=True, fragile=True, contents="smart speaker"); case(p, RELABEL, "lithium and fragile, only fragile mark",
                                                                             lp=label_of(p, marks=["fragile"]))
    p = parcel(17, pincode="190001", city="Srinagar"); case(p, HOLD, "carrier doesn't serve the pincode")
    p = parcel(18); case(p, DISPATCH, "photo in dim light", post=lambda im: ImageEnhance.Brightness(im).enhance(0.5))
    p = parcel(19); case(p, DISPATCH, "photo at a 12° angle", post=lambda im: im.rotate(12, fillcolor=(176, 136, 92)))
    p = parcel(20); case(p, RELABEL, "motion blur across the whole label", post=motion)
    p = parcel(21); case(p, RELABEL, "glare washes out the barcode", post=glare)
    p = parcel(22); case(p, RELABEL, "smudged patch", lp=label_of(p, smudge=True))
    p = parcel(23); case(p, DISPATCH, "photo slightly soft", post=lambda im: im.filter(ImageFilter.GaussianBlur(1.2)))
    p = parcel(24); case(p, HOLD, "tracking valid but belongs to another parcel", lp=label_of(p, awb=parcels[0]["awb"]))
    p = parcel(25); case(p, RELABEL, "no weight printed", read={"weight_kg": None})
    p = parcel(26); case(p, DISPATCH, "first name shortened on the label (Vik for Vikram)",
                         lp=label_of(p, name="Vik " + p["name"].split()[1]))
    p = parcel(27); case(p, DISPATCH, "photo at a 35° angle", post=lambda im: im.rotate(35, fillcolor=(176, 136, 92)))
    p = parcel(28); case(p, DISPATCH, "glare on the address corner only, barcode clear", post=corner_glare)

    with open(work / "manifest.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["parcel_id", "order_id", "awb", "ship_to_name", "city", "pincode", "contents", "contains_lithium",
                    "fragile", "scale_kg", "photo"])
        for p in parcels:
            w.writerow([p["parcel_id"], p["order_id"], p["awb"], p["name"], p["city"], p["pincode"], p["contents"],
                        p["lithium"], p["fragile"], p["scale_kg"], f"{p['parcel_id']}.jpg"])
    mock = {}
    for k, (pid, (lp, post)) in enumerate(labels.items()):
        img = gen.label(lp, 200 + k)
        if post:
            img = post(img)
        img.convert("RGB").save(work / "photos" / f"{pid}.jpg", quality=85)
        r = {"readable": True, "label_condition": "good", "carrier": "Swiftline Express", "tracking_number": lp["awb"],
             "ship_to_name": lp["name"], "ship_to_street": lp["street"], "ship_to_city": lp["city"],
             "ship_to_pincode": lp["pincode"], "order_ref": lp["order_id"], "weight_kg": lp["label_kg"],
             "marks": lp["marks"], "confidence": 0.9}
        r.update(reads[pid])
        mock[f"{pid}.jpg"] = r
    (work / "mock.json").write_text(json.dumps(mock))
    return expect


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="label_eval_"))
    expect = build(work)
    vision, picked, mixed = MockVision(work / "mock.json"), None, None
    if live.MODEL:
        # Checks here compare items across the batch, so the batch stays whole: the real model reads the
        # sampled items, the simulated readings cover the rest, and only the sampled items are scored.
        live.load_env(ROOT)
        picked = set(live.spread([k for k in expect if not k.startswith('__none__')], 4))
        meter = live.Meter(ChatVision(live.provider(), live.model_name()), {"assess": 1})
        mixed = vision = live.Mixed(meter, vision, lambda photo, ctx: next((c for c in picked if Path(photo).stem == c), None))
    results = check_batch(load_manifest(work / "manifest.csv"), work / "photos", vision,
                          load_rules(ROOT / "rules" / "dispatch_rules.json"))
    rows = []
    for r in results:
        if picked is not None and r.parcel.parcel_id not in picked:
            continue
        exp, why = expect[r.parcel.parcel_id]
        ok = r.route == exp
        if mixed and r.parcel.parcel_id in mixed.failed_keys:
            ok = False
        rows.append((r.parcel.parcel_id, why, exp, r.route, r.findings[0].code if r.findings else "", ok))
    n, passed = len(rows), sum(x[5] for x in rows)
    leaks = [x for x in rows if x[2] != DISPATCH and x[3] == DISPATCH]
    lines = ["# Parcel label scenario eval", "",
             f"**{passed}/{n} parcels pass ({passed / n:.0%})** · bad labels cleared for pickup: {len(leaks)}", "",
             "Label photos are generated fresh on each run and checked as one batch; the model's reading is simulated "
             "from what was printed, so this measures the label rules and the pixel check.", "",
             "| Parcel | Scenario | Expected | Got | First finding | |", "|---|---|---|---|---|---|"]
    lines += [f"| {a} | {b} | {c} | {d} | {e} | {'✅' if ok else '❌'} |" for a, b, c, d, e, ok in rows]
    misses = [x for x in rows if not x[5]]
    if misses:
        lines += ["", "## Known misses", ""] + [f"- {a} ({b}): {d}, expected {c}" for a, b, c, d, e, _ in misses]
    if mixed:
        lines[0] += " (model mode)"
        lines.insert(2, f"Model: {live.model_name() or 'default'} via {live.provider()} · {live.line(mixed.meter)} · "
                        "only the sampled items are scored; failed answers count as misses")
        (ROOT / "evals" / "results_model.md").write_text("\n".join(lines) + "\n")
    else:
        (ROOT / "evals" / "results.md").write_text("\n".join(lines) + "\n")
    for a, b, c, d, e, ok in rows:
        print(f"{'PASS' if ok else 'FAIL'}  {a}  {c:<8} {d:<8} {b}  {e}")
    print(f"\n{'model: ' if mixed else ''}{passed}/{n} scenarios pass ({passed / n:.0%}); bad labels cleared: {len(leaks)}")
    if mixed:
        print(live.line(mixed.meter))
        return 0
    return 0 if passed / n >= PASS_FLOOR else 1


if __name__ == "__main__":
    raise SystemExit(main())
