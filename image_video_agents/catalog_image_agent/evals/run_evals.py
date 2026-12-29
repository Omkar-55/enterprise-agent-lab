"""Scenario eval: harder product images drawn fresh on each run, in two sets.

Each case draws one main image and checks it against the channel's rules, with the model's reading
simulated from what was drawn (its colour, overlays, product match). The pixel checks run for real.

- dev: cases used while improving the checks.
- held_out: written and committed together with the dev set, before any tuning, and never used to tune.

    python evals/run_evals.py            # both sets; writes evals/results.md
    python evals/run_evals.py --model    # 3 images per set with DeepSeek Flash (see evals/live.py)
Exit code 1 if either set drops below the floor in this file (default run only).
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "evals")]

import make_sample_catalog as gen  # noqa: E402
from catalog_agent.image_checks import check_image  # noqa: E402
from catalog_agent.pipeline import vision_issues  # noqa: E402
from catalog_agent.schemas import SKU, VisionResult  # noqa: E402
from catalog_agent.vision import ChatVision  # noqa: E402
import live  # noqa: E402

PASS_FLOOR = {"dev": 0.70, "held_out": 0.50}
EVAL_MODEL_CALLS = (6, 6)   # model mode, default sample
RULES = json.loads((ROOT / "rules" / "channels.json").read_text())
RED, GREEN, NAVY, BLACK, WHITE, BEIGE = (200, 30, 40), (40, 150, 70), (25, 35, 90), (25, 25, 25), (250, 250, 250), (220, 200, 165)


def img(drawer, colour, size=(1200, 1200), bg=(255, 255, 255), scale=None, blur=0, shadow=False, outline=False):
    def draw(path):
        im = Image.new("RGB", size, bg)
        d = ImageDraw.Draw(im)
        s = scale or min(size) * 0.33
        cx, cy = size[0] // 2, size[1] // 2
        if shadow:
            d.ellipse((cx - s * 1.2, cy + s * 1.05, cx + s * 1.2, cy + s * 1.35), fill=(225, 225, 225))
        drawer(d, cx, cy, s, colour)
        if blur:
            im = im.filter(ImageFilter.GaussianBlur(blur))
        im.save(path, "JPEG", quality=90)
    return draw


TITLES = {"mug": "Northwind Stoneware Coffee Mug 350 ml", "bottle": "Northwind Steel Water Bottle 750 ml",
          "tshirt": "Northwind Crew Neck T-Shirt", "sneaker": "Northwind Court Low Sneaker", "lamp": "Northwind Table Lamp"}


def case(drawer, colour_name, sheet_colour, channel="marketplace", model_colour=None, **kw):
    return {"draw": img(drawer, kw.pop("rgb"), **kw), "sheet": sheet_colour, "channel": channel,
            "model_colour": model_colour or colour_name, "title": TITLES[drawer.__name__]}


CASES = {
    "dev": {
        "D01": ("clean red mug", case(gen.mug, "red", "red", rgb=RED), set()),
        "D02": ("light grey studio background", case(gen.mug, "red", "red", rgb=RED, bg=(228, 228, 228)), {"BACKGROUND_NOT_WHITE"}),
        "D03": ("product fills half the frame", case(gen.mug, "red", "red", rgb=RED, scale=230), {"PRODUCT_TOO_SMALL"}),
        "D04": ("900 px image", case(gen.mug, "red", "red", rgb=RED, size=(900, 900)), {"LOW_RESOLUTION"}),
        "D05": ("4:3 image", case(gen.bottle, "black", "black", rgb=BLACK, size=(1600, 1200)), {"NOT_SQUARE"}),
        "D06": ("out of focus", case(gen.mug, "red", "red", rgb=RED, blur=6), {"BLURRY"}),
        "D07": ("sheet says red, mug is green", case(gen.mug, "green", "red", rgb=GREEN), {"COLOR_MISMATCH"}),
        "D08": ("navy tee listed as blue", case(gen.tshirt, "navy", "blue", rgb=NAVY), set()),
    },
    "held_out": {
        "H01": ("white sneaker on white", case(gen.sneaker, "white", "white", rgb=WHITE), set()),
        "H02": ("off-white background (245)", case(gen.mug, "red", "red", rgb=RED, bg=(245, 245, 245)), set()),
        "H03": ("soft shadow under the product", case(gen.bottle, "black", "black", rgb=BLACK, shadow=True), set()),
        "H04": ("black bottle listed as charcoal", case(gen.bottle, "black", "charcoal", rgb=BLACK), set()),
        "H05": ("slightly soft but fine", case(gen.mug, "red", "red", rgb=RED, blur=1.2), set()),
        # H06 and H07 first expected "no issues", which was wrong: the lamp as drawn fills 68% of the frame (the
        # rule is 70%), and the own site allows 1.25:1, not 4:3. The expectations were corrected, not the checks.
        "H06": ("beige lamp listed as brown (fills 68%)", case(gen.lamp, "beige", "brown", rgb=BEIGE), {"PRODUCT_TOO_SMALL"}),
        "H07": ("4:3 on the own site (allows up to 1.25:1)", case(gen.mug, "red", "red", channel="own_site", rgb=RED, size=(1600, 1200)), {"NOT_SQUARE"}),
        "H08": ("sheet says blue, mug is red", case(gen.mug, "red", "blue", rgb=RED), {"COLOR_MISMATCH"}),
    },
}


def main(sets=("dev", "held_out")) -> int:
    work = Path(tempfile.mkdtemp(prefix="catalog_eval_"))
    table, fails = {}, False
    meter = None
    if live.MODEL:
        live.load_env(ROOT)
        meter = live.Meter(ChatVision(live.provider(), live.model_name()), {"analyze": 1})
    for s in sets:
        rows = []
        for name, (why, c, want) in live.sample({k: v for k, v in CASES[s].items() if not (live.MODEL and (False))}, 3).items():
            path = work / f"{name}.jpg"
            c["draw"](path)
            rules = RULES[c["channel"]]
            rep = check_image(path, rules)
            sku = SKU(sku=name, title=c["title"], brand="Northwind", category="Test", color=c["sheet"],
                      material="", channel=c["channel"], image_file=path.name)
            if meter:
                try:
                    v = meter.analyze(path, sku, rules).result
                except live.ModelFailed as e:
                    rows.append((name, why, "-", f"model answer unusable ({e})", False))
                    print(f"FAIL  {s:<8} {name}  {why}  model answer unusable ({e})")
                    continue
            else:
                v = VisionResult(product_type="product", matches_sku=True, primary_color=c["model_colour"], alt_text="A product", seo_title="Northwind product",
                             bullets=["a", "b", "c"], confidence=0.9)
            got = {i.code for i in rep.issues + vision_issues(v, sku, rep.metrics.dominant_color, rules)}
            m = rep.metrics
            shown = (", ".join(sorted(got)) or "no issues") + f" (fill {m.product_fill:.2f}, pixels say {m.dominant_color}, sharp {m.sharpness})"
            problems = []
            if want - got:
                problems.append("missed " + ", ".join(sorted(want - got)))
            if got - want:
                problems.append("extra " + ", ".join(sorted(got - want)))
            rows.append((name, why, shown, "; ".join(problems), not problems))
            print(f"{'PASS' if not problems else 'FAIL'}  {s:<8} {name}  {why}  [{shown}]  {'; '.join(problems)}")
        table[s] = rows
        fails |= sum(r[4] for r in rows) / len(rows) < PASS_FLOOR[s]
    shutil.rmtree(work, ignore_errors=True)
    lines = ["# Catalog image QA scenario eval", ""]
    for s, rows in table.items():
        p = sum(r[4] for r in rows)
        lines.append(f"**{s.replace('_', '-')}: {p}/{len(rows)} ({p / len(rows):.0%})**  ")
    lines += ["", "Pass means exactly the expected issues are raised for the image, nothing missed and nothing extra. "
              "The held-out set was written and committed with the dev set before any tuning and is never used to tune.", ""]
    for s, rows in table.items():
        lines += [f"## {s.replace('_', '-')}", "", "| Case | Scenario | Result | Problems | |", "|---|---|---|---|---|"]
        lines += [f"| {a} | {b} | {c} | {d or '-'} | {'✅' if ok else '❌'} |" for a, b, c, d, ok in rows]
        lines.append("")
    if meter:
        lines[0] += " (model mode)"
        lines.insert(2, f"Model: {live.model_name() or 'default'} via {live.provider()} · {live.line(meter)}  ")
    (ROOT / "evals" / ("results_model.md" if meter else "results.md")).write_text("\n".join(lines))
    for s, rows in table.items():
        p = sum(r[4] for r in rows)
        print(f"{'model ' if meter else ''}{s}: {p}/{len(rows)} scenarios pass ({p / len(rows):.0%})")
    if meter:
        print(live.line(meter))
        return 0
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
