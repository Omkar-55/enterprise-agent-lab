"""Generate synthetic back-of-pack artwork: the last approved version and four new proofs.

A fictional snack brand. 120 x 80 mm at 10 px/mm. Writes samples/artwork/*.png and
samples/layout_truth.json (where each field was drawn, used to build the saved model readings).

python scripts/make_sample_artwork.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from proof_agent.ean import bars  # noqa: E402

W, H = 1200, 800
REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
DECK = json.loads((ROOT / "samples" / "copy_deck.json").read_text())


def f(path, size):
    return ImageFont.truetype(path, size) if Path(path).exists() else ImageFont.load_default()


def g(box):  # pixels -> 0-1000 grid [ymin, xmin, ymax, xmax]
    x0, y0, x1, y1 = box
    return [round(y0 / H * 1000), round(x0 / W * 1000), round(y1 / H * 1000), round(x1 / W * 1000)]


def paragraph(d, x, y, width, text, bold_words, size=19):
    """Word-wrapped text; words in bold_words drawn in bold. Returns the bottom y."""
    rf, bf = f(REG, size), f(BOLD, size)
    cx, line_h = x, int(size * 1.35)
    for word in text.split():
        core = word.strip(".,():%")
        font = bf if core in bold_words else rf
        w = d.textlength(word + " ", font=font)
        if cx + w > x + width:
            cx, y = x, y + line_h
        d.text((cx, y), word, font=font, fill=(20, 20, 20))
        cx += w
    return y + line_h


def artwork(v: dict) -> tuple[Image.Image, dict]:
    img = Image.new("RGB", (W, H), (255, 250, 240))
    d = ImageDraw.Draw(img)
    boxes = {}
    d.rectangle((0, 0, W, 110), fill=(196, 30, 58))
    d.text((40, 22), "KESTREL", font=f(BOLD, 46), fill="white")
    d.text((330, 36), v["product_name"], font=f(BOLD, 34), fill="white")
    boxes["product_name"] = g((330, 30, 330 + d.textlength(v["product_name"], font=f(BOLD, 34)), 80))
    y = paragraph(d, 40, 140, 620, v["ingredients"], v["bold"])
    boxes["ingredients"] = g((40, 135, 660, y))
    y0 = y + 14
    y = paragraph(d, 40, y0, 620, v["allergen_statement"], {"Milk.", "Milk", "Peanuts.", "Peanuts"}, 19)
    boxes["allergen_statement"] = g((40, y0 - 4, 660, y))
    for key in ("best_before", "manufacturer", "licence_no"):
        y0 = y + 10
        d.text((40, y0), v[key], font=f(REG, 17), fill=(40, 40, 40))
        boxes[key] = g((40, y0, 40 + d.textlength(v[key], font=f(REG, 17)), y0 + 22))
        y = y0 + 22
    # nutrition table
    tx, ty = 720, 140
    d.rectangle((tx, ty, tx + 440, ty + 230), outline=(20, 20, 20), width=2)
    d.text((tx + 14, ty + 10), "Nutrition per 100 g", font=f(BOLD, 20), fill=(20, 20, 20))
    for i, (k, val) in enumerate(v["nutrition"].items()):
        yy = ty + 50 + i * 42
        d.line((tx, yy - 6, tx + 440, yy - 6), fill=(120, 120, 120))
        d.text((tx + 14, yy), k, font=f(REG, 19), fill=(20, 20, 20))
        d.text((tx + 426, yy), val, font=f(REG, 19), fill=(20, 20, 20), anchor="ra")
    boxes["nutrition"] = g((tx, ty, tx + 440, ty + 230))
    # veg mark
    if v["veg_mark"]:
        d.rectangle((720, 400, 770, 450), outline=(0, 128, 0), width=5)
        d.ellipse((732, 412, 758, 438), fill=(0, 128, 0))
        boxes["veg_mark"] = g((720, 400, 770, 450))
    # net quantity, measured later from the pixels
    nf = f(BOLD, v["net_size"])
    d.text((800, 400), v["net_quantity"], font=nf, fill=(20, 20, 20))
    bb = d.textbbox((800, 400), v["net_quantity"], font=nf)
    boxes["net_quantity"] = g((bb[0] - 6, bb[1] - 6, bb[2] + 6, bb[3] + 6))
    # barcode
    code, mod = v["ean13"], 3
    bx, by = 760, 520
    for i, b in enumerate(bars(code)):
        if b == "1":
            d.rectangle((bx + i * mod, by, bx + i * mod + mod - 1, by + 150), fill=(0, 0, 0))
    d.text((bx + 95 * mod // 2, by + 158), code, font=f(REG, 22), fill=(0, 0, 0), anchor="ma")
    boxes["ean13"] = g((bx - 10, by, bx + 95 * mod + 10, by + 190))
    return img, boxes


def main():
    fd = DECK["fields"]
    allergen_words = {"Milk", "Peanuts"}
    approved = dict(fd, bold={"Milk"}, nutrition=dict(DECK["nutrition_per_100g"]), veg_mark=True, net_size=46,
                    ean13=DECK["ean13"])
    v1 = dict(approved, product_name="Classic Salted Potato Chips",
              ingredients="Ingredients: Potato (64%), Sunflower Oil, Sea Salt, Milk Solids, Natural Flavour.")
    versions = {
        "v1_approved": v1,
        "proof_A": approved,                                                         # exactly the change asked for
        "proof_B": dict(approved, nutrition=dict(approved["nutrition"], **{"Sodium (mg)": "48"})),  # unrequested edit
        "proof_C": dict(approved, bold=set(), ean13="8901234567903"),                # allergen not bold, bad barcode
        "proof_D": dict(approved, net_size=24, veg_mark=False),                      # net qty too small, no veg mark
    }
    out = ROOT / "samples" / "artwork"
    out.mkdir(parents=True, exist_ok=True)
    truth = {}
    for name, v in versions.items():
        img, boxes = artwork(v)
        img.save(out / f"{name}.png", optimize=True)
        truth[name] = {"boxes": boxes, "bold": sorted(v["bold"] & allergen_words), "veg_mark": v["veg_mark"],
                       "fields": {k: v[k] for k in fd}, "ean13": v["ean13"], "nutrition": v["nutrition"]}
    (ROOT / "samples" / "layout_truth.json").write_text(json.dumps(truth, indent=1))
    print("wrote", len(versions), "artworks")


if __name__ == "__main__":
    main()
