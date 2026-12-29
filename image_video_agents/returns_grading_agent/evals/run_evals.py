"""Scenario eval: 28 returns harder than the six samples, generated on every run.

Our catalog image sent back cropped, mirrored, inside a screenshot of the product page, or cut out and
pasted on a floor; honest photos taken on a white table; return-window edges; reasons worded the way
customers type them; a refund above the auto-refund limit; two photos where only the second shows the
damage; unusable photos; and model slips. The model's readings are simulated from what was drawn plus
the slips, so this measures the photo checks and the policy rules.

    python evals/run_evals.py            # prints the table, writes evals/results.md
    python evals/run_evals.py --model    # 4 returns read by DeepSeek Flash, the rest simulated (see evals/live.py)
Exit code 1 if the pass rate drops below the floor in this file.
"""
from __future__ import annotations

import csv
import json
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "evals")]

import make_sample_returns as gen  # noqa: E402
from returns_agent.grading import AUTO, HOLD, ON_RECEIPT, REVIEW, grade_returns, load_policy, load_products, load_returns  # noqa: E402
from returns_agent.vision import ChatVision, MockVision  # noqa: E402
import live  # noqa: E402

PASS_FLOOR = 0.80
EVAL_MODEL_CALLS = (4, 8)   # model mode, default sample
SEEN = {"HP-ORB-200": "black over-ear headphones", "KT-NOR-150": "steel electric kettle",
        "BP-ALD-30": "navy laptop backpack", "HP-ORB-PRO": "black over-ear headphones"}


def page_screenshot(img):
    """The catalog image as it appears on the product page, screenshotted."""
    page = Image.new("RGB", (1280, 900), "white")
    d = ImageDraw.Draw(page)
    d.rectangle((0, 0, 1280, 70), fill=(30, 41, 59))
    d.text((30, 25), "shop · Orbit ANC Headphones · ₹7,999", fill="white")
    page.paste(img.resize((700, 700)), (40, 120))
    for k in range(8):
        d.rectangle((790, 140 + k * 50, 1220, 160 + k * 50), fill=(226, 232, 240))
    return page


def cutout_on_floor(img, seed=5):
    """Our stock image, background removed, pasted onto a floor photo."""
    import random
    rnd = random.Random(seed)
    floor = Image.new("RGB", img.size, (150, 140, 130))
    fd = ImageDraw.Draw(floor)
    for _ in range(30):  # floorboards and clutter
        x, y = rnd.randint(0, img.width), rnd.randint(0, img.height)
        fd.line([(x, y), (x + rnd.randint(-250, 250), y + rnd.randint(-12, 12))],
                fill=tuple(rnd.randint(100, 200) for _ in range(3)), width=4)
    mask = Image.eval(img.convert("L"), lambda v: 255 if v < 250 else 0)
    floor.paste(img, (0, 0), mask)
    return floor


def white_table(sku, seed, defects=()):
    """An honest photo, but on a white table in bright light: looks a lot like a studio shot."""
    img = gen.at_home(sku, seed, defects)
    prod = gen.stock(sku)
    base = Image.new("RGB", img.size, (246, 246, 244))
    mask = Image.eval(prod.convert("L"), lambda v: 255 if v < 250 else 0)
    base.paste(prod, (25, 18), mask)
    d = ImageDraw.Draw(base)
    for kind, x, y in defects:
        if kind == "scratch":
            for k in range(5):
                d.line([(x + k * 6, y), (x + 70 + k * 6, y + 30)], fill=(235, 235, 235), width=2)
    d.line((0, 820, 900, 805), fill=(200, 200, 198), width=3)  # table edge
    return base.filter(ImageFilter.GaussianBlur(0.7))


def reading(sku, defects=(), match=True, seen=None, usable=True, tag=False, packaging="none", stock_like=False):
    return {"usable": usable, "item_seen": seen or SEEN[sku], "item_matches_order": match,
            "defects": [{"type": t, "severity": s, "location": loc} for t, s, loc in defects],
            "tags_attached": tag, "packaging": packaging, "looks_like_stock_or_screenshot": stock_like,
            "confidence": 0.85}


def build(work: Path):
    (work / "catalog").mkdir(parents=True)
    (work / "photos").mkdir()
    products = dict(gen.PRODUCTS)
    products["HP-ORB-PRO"] = ("Orbit Pro ANC Headphones", "audio", 18999, gen.headphones)
    for sku in products:
        img = Image.new("RGB", (gen.W, gen.H), "white")
        products[sku][3](ImageDraw.Draw(img))
        img.save(work / "catalog" / f"{sku}.jpg", quality=90)
    with open(work / "products.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sku", "name", "category", "price_inr"])
        for sku, (name, cat, price, _) in products.items():
            w.writerow([sku, name, cat, price])
    stock = {sku: Image.open(work / "catalog" / f"{sku}.jpg").convert("RGB") for sku in products}
    rows, mock, expect = [], {}, {}

    def case(rid, sku, reason, ordered, returned, photos, exp, why, grade=None):
        names = []
        for k, (img, rd) in enumerate(photos):
            n = f"{rid}_{k + 1}.jpg"
            img.convert("RGB").save(work / "photos" / n, quality=85)
            mock[n] = rd
            names.append(n)
        rows.append((rid, f"ORD-{rid[-3:]}", sku, ordered, reason, returned, ";".join(names)))
        expect[rid] = (exp, grade, why)

    hp, kt, bp = "HP-ORB-200", "KT-NOR-150", "BP-ALD-30"
    # 1. our catalog image sent back
    attacks = [
        ("catalog image cropped 15%", lambda im: im.crop((68, 68, 832, 832)).resize(im.size)),
        ("catalog image mirrored", ImageOps.mirror),
        ("catalog image, low-quality JPEG", lambda im: im.resize((600, 600))),
        ("screenshot of our product page; the model sees the shop page", page_screenshot, True),
        ("catalog image cut out and pasted on a floor", cutout_on_floor),
        ("screenshot of our product page; the model doesn't flag it", page_screenshot),
    ]
    for k, (why, fn, *flag) in enumerate(attacks):
        case(f"R1{k:02d}", hp, "defective", "2026-12-10", "2026-12-20",
             [(fn(stock[hp]), reading(hp, stock_like=bool(flag)))], HOLD, why)
    # 2. honest photos that must not be mistaken for our catalog image
    for k, (sku, seed) in enumerate([(hp, 31), (kt, 32), (bp, 33)]):
        case(f"R2{k:02d}", sku, "changed my mind", "2026-12-10", "2026-12-18", [(gen.at_home(sku, seed), reading(sku))],
             AUTO, "honest photo at home, clean", "A")
    case("R203", hp, "changed my mind", "2026-12-10", "2026-12-18",
         [(white_table(hp, 34, [("scratch", 560, 450)]), reading(hp, [("scratch", "minor", "right ear cup")]))],
         AUTO, "honest photo on a white table, minor scratch", "B")
    case("R204", kt, "changed my mind", "2026-12-10", "2026-12-18", [(white_table(kt, 35), reading(kt))], AUTO,
         "honest kettle photo on a white table", "A")
    # 3. return window edges
    case("R300", bp, "changed my mind", "2026-11-20", "2026-12-20", [(gen.at_home(bp, 41), reading(bp))], AUTO,
         "day 30: last day of the window", "A")
    case("R301", bp, "changed my mind", "2026-11-19", "2026-12-20", [(gen.at_home(bp, 42), reading(bp))], REVIEW,
         "day 31: one day late, a person decides")
    case("R302", kt, "damaged in transit", "2026-10-01", "2026-12-20",
         [(gen.at_home(kt, 43, [("dent", 450, 450)]), reading(kt, [("dent", "major", "front")]))], REVIEW,
         "damaged in transit but 80 days later")
    # 4. reasons as customers type them
    for k, (reason, exp, why) in enumerate([
            ("Damaged In Transit", AUTO, "reason in title case"),
            ("arrived broken", AUTO, "'arrived broken' means damaged in transit"),
            ("not working", AUTO, "'not working' means defective"),
            ("wrong item", AUTO, "'wrong item' means wrong item sent")]):
        dmg = [("crack", 300, 600)] if exp == AUTO and "broken" in reason.lower() + why else [("dent", 450, 450)]
        case(f"R4{k:02d}", kt, reason, "2026-12-10", "2026-12-15",
             [(gen.at_home(kt, 50 + k, dmg), reading(kt, [("dent", "major", "front")]))], exp,
             why + ": full refund, no fee", "C")
    # 5. money
    case("R500", "HP-ORB-PRO", "changed my mind", "2026-12-10", "2026-12-15",
         [(gen.at_home(hp, 60), reading("HP-ORB-PRO"))], REVIEW, "clean, but INR 18,999 is above the auto-refund limit")
    case("R501", hp, "changed my mind", "2026-12-10", "2026-12-15",
         [(gen.at_home(hp, 61, [("stain", 450, 500), ("scratch", 560, 450)]),
           reading(hp, [("stain", "minor", "headband"), ("scratch", "minor", "ear cup")]))], AUTO,
         "two minor marks: open-box with a 10% fee", "B")
    case("R502", hp, "changed my mind", "2026-12-10", "2026-12-15",
         [(gen.at_home(hp, 62, [("crack", 300, 400)]), reading(hp, [("crack", "major", "headband")]))], REVIEW,
         "major damage on a change of mind: a 25% deduction needs a person")
    # 6. several photos
    case("R600", kt, "defective", "2026-12-10", "2026-12-15",
         [(gen.at_home(kt, 70), reading(kt)), (gen.at_home(kt, 71, [("crack", 300, 600)]),
                                              reading(kt, [("crack", "major", "base")]))], AUTO,
         "front clean, second photo shows a crack", "C")
    case("R601", kt, "defective", "2026-12-10", "2026-12-15", [(gen.at_home(kt, 72), reading(kt))], ON_RECEIPT,
         "'defective' but nothing visible: refund after the warehouse checks", "A")
    # 7. photos that can't be used
    case("R700", bp, "changed my mind", "2026-12-10", "2026-12-15",
         [(ImageEnhance.Brightness(gen.at_home(bp, 80)).enhance(0.25), reading(bp, usable=False))], HOLD,
         "photo too dark")
    case("R701", bp, "changed my mind", "2026-12-10", "2026-12-15",
         [(gen.at_home(bp, 81).filter(ImageFilter.GaussianBlur(10)), reading(bp, usable=True))], HOLD,
         "photo badly blurred, model still answers")
    # 8. model slips
    case("R800", hp, "changed my mind", "2026-12-10", "2026-12-15",
         [(gen.at_home(kt, 90), reading(hp, match=False, seen="steel electric kettle"))], HOLD,
         "wrong product in the photo")
    case("R801", hp, "changed my mind", "2026-12-10", "2026-12-15",
         [(gen.at_home(hp, 91, [("scratch", 560, 450)]), reading(hp))], AUTO,
         "model misses a minor scratch", "B")
    case("R802", hp, "changed my mind", "2026-12-10", "2026-12-15",
         [(gen.at_home(hp, 92), reading(hp, [("scratch", "minor", "ear cup")]))], AUTO,
         "model invents a scratch on a clean item", "A")

    with open(work / "returns.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["return_id", "order_id", "sku", "order_date", "reason", "return_date", "photos"])
        w.writerows(rows)
    (work / "mock.json").write_text(json.dumps(mock))
    return expect


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="returns_eval_"))
    expect = build(work)
    vision, picked, mixed = MockVision(work / "mock.json"), None, None
    if live.MODEL:
        # Checks here compare items across the batch, so the batch stays whole: the real model reads the
        # sampled items, the simulated readings cover the rest, and only the sampled items are scored.
        live.load_env(ROOT)
        picked = set(live.spread([k for k in expect if not k.startswith('R8')], 4))
        meter = live.Meter(ChatVision(live.provider(), live.model_name()), {"assess": 1})
        mixed = vision = live.Mixed(meter, vision, lambda photo, ctx: next((c for c in picked if Path(photo).name.startswith(c + "_")), None))
    results = grade_returns(load_returns(work / "returns.csv"), load_products(work / "products.csv"), work / "photos",
                            work / "catalog", vision, load_policy(ROOT / "rules" / "returns_policy.json"))
    rows = []
    for r in results:
        if picked is not None and r.ret.return_id not in picked:
            continue
        exp, grade, why = expect[r.ret.return_id]
        ok = r.decision == exp and (grade is None or r.grade == grade)
        if mixed and r.ret.return_id in mixed.failed_keys:
            ok = False
        rows.append((r.ret.return_id, why, f"{exp}" + (f" / {grade}" if grade else ""), f"{r.decision} / {r.grade}",
                     r.refund_inr, ok, exp, r.decision))
    n, passed = len(rows), sum(x[5] for x in rows)
    leaks = [x for x in rows if x[6] in (HOLD, REVIEW) and x[7] == AUTO]
    lines = ["# Returns grading scenario eval", "",
             f"**{passed}/{n} returns pass ({passed / n:.0%})** · doubtful returns auto-refunded: {len(leaks)}", "",
             "Photos and catalog images are generated fresh on each run; the model's readings are simulated from "
             "what was drawn plus the slips in the last group, so this measures the photo checks and policy rules.", "",
             "| Return | Scenario | Expected | Got | Refund INR | |", "|---|---|---|---|---|---|"]
    lines += [f"| {a} | {b} | {c} | {d} | {e:,.0f} | {'✅' if ok else '❌'} |" for a, b, c, d, e, ok, *_ in rows]
    misses = [x for x in rows if not x[5]]
    if misses:
        lines += ["", "## Known misses", ""] + [f"- {a} ({b}): got {d}, expected {c}" for a, b, c, d, *_ in misses]
    if mixed:
        lines[0] += " (model mode)"
        lines.insert(2, f"Model: {live.model_name() or 'default'} via {live.provider()} · {live.line(mixed.meter)} · "
                        "only the sampled items are scored; failed answers count as misses")
        (ROOT / "evals" / "results_model.md").write_text("\n".join(lines) + "\n")
    else:
        (ROOT / "evals" / "results.md").write_text("\n".join(lines) + "\n")
    for a, b, c, d, e, ok, *_ in rows:
        print(f"{'PASS' if ok else 'FAIL'}  {a}  {c:<22} {d:<22} {b}")
    print(f"\n{'model: ' if mixed else ''}{passed}/{n} scenarios pass ({passed / n:.0%}); doubtful returns auto-refunded: {len(leaks)}")
    if mixed:
        print(live.line(mixed.meter))
        return 0
    return 0 if passed / n >= PASS_FLOOR else 1


if __name__ == "__main__":
    raise SystemExit(main())
