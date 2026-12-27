"""Generate synthetic shelf photos for three stores from the planogram, each with
realistic execution problems. Brands are fictional.

    python scripts/make_sample_photos.py
"""
from __future__ import annotations

import copy
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
PLAN = json.loads((ROOT / "samples" / "planogram.json").read_text())
W, H = 1600, 1000
X0, X1 = 40, 1560
PX_PER_CM = (X1 - X0) / PLAN["shelf_width_cm"]
WALL, SHELF = (236, 230, 218), (105, 74, 50)
SHELF_BOTTOMS = [330, 640, 950]  # y of the shelf edge under each shelf
SHELF_EDGE = 22
PRODUCT_H = [210, 230, 170]


def font(size, bold=False):
    p = f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def plan_layout():
    """Planogram -> per shelf list of items: dict(sku, name, brand, color, width_cm, price) or a gap."""
    shelves = []
    for s in PLAN["shelves"]:
        items, tags = [], []
        for slot in s["slots"]:
            tags.append((sum(i["width_cm"] for i in items), slot["price"], slot["sku"]))
            for _ in range(slot["facings"]):
                items.append({k: slot[k] for k in ("sku", "name", "brand", "color", "width_cm")})
        shelves.append({"items": items, "tags": tags})
    return shelves


def draw_store(layout, out: Path, darken: float = 1.0, seed: int = 0):
    rnd = random.Random(seed)
    img = Image.new("RGB", (W, H), WALL)
    d = ImageDraw.Draw(img)
    for si, shelf in enumerate(layout):
        bottom = SHELF_BOTTOMS[si]
        x = X0
        for it in shelf["items"]:
            w = it["width_cm"] * PX_PER_CM
            if it.get("gap"):
                x += w
                continue
            h = PRODUCT_H[si] - rnd.randint(0, 12)
            top = bottom - h
            col = tuple(it["color"])
            d.rectangle((x + 3, top, x + w - 3, bottom), fill=col, outline=tuple(max(0, c - 60) for c in col), width=2)
            d.rectangle((x + 3, top + h * 0.28, x + w - 3, top + h * 0.28 + 58), fill=(250, 248, 240))
            brand = "SUNRISE" if it["brand"] == "Sunrise Foods" else it["brand"].split()[0].upper()
            short = it["name"].split()[0] if len(it["name"].split()[0]) > 3 else it["name"].split()[1]
            d.text((x + 8, top + h * 0.28 + 3), brand[:9], font=font(13, True), fill=(40, 40, 40))
            d.text((x + 8, top + h * 0.28 + 20), short[:9], font=font(13), fill=(40, 40, 40))
            d.text((x + 8, top + h * 0.28 + 37), it["sku"].split("-", 1)[1][:7], font=font(12), fill=(90, 90, 90))
            x += w
        d.rectangle((0, bottom, W, bottom + SHELF_EDGE), fill=SHELF)
        for x_cm, price, sku in shelf["tags"]:
            tx = X0 + x_cm * PX_PER_CM + 6
            d.rectangle((tx, bottom + 3, tx + 92, bottom + SHELF_EDGE - 3), fill=(255, 255, 255))
            d.text((tx + 4, bottom + 3), f"Rs {price}", font=font(13, True), fill=(200, 20, 20))
    d.rectangle((0, 0, W, 40), fill=(70, 70, 70))
    d.text((20, 10), PLAN["bay_id"], font=font(18, True), fill=(255, 255, 255))
    if darken != 1.0:
        img = Image.eval(img, lambda v: int(v * darken))
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "JPEG", quality=86)


def gap(width_cm):
    return {"gap": True, "width_cm": width_cm}


def main():
    base = plan_layout()

    # Store A: on plan.
    draw_store(base, ROOT / "samples" / "photos" / "store_A_bay07.jpg", seed=1)

    # Store B: apple juice sold out, muesli down to 1 facing, an extra honey jar in the jam block.
    b = copy.deepcopy(base)
    b[1]["items"] = [gap(i["width_cm"]) if i["sku"] == "SF-JUA-1L" else i for i in b[1]["items"]]
    mue = [k for k, i in enumerate(b[0]["items"]) if i["sku"] == "SF-MUE-750"]
    for k in mue[1:]:
        b[0]["items"][k] = gap(b[0]["items"][k]["width_cm"])
    honey = next(i for i in b[2]["items"] if i["sku"] == "HB-HON-500")
    jam = [k for k, i in enumerate(b[2]["items"]) if i["sku"] == "SF-JAM-500"]
    b[2]["items"][jam[-1]] = copy.deepcopy(honey)
    draw_store(b, ROOT / "samples" / "photos" / "store_B_bay07.jpg", seed=2)

    # Store C: peanut butter tag shows the old price, a competitor's oats sit in two oats facings.
    c = copy.deepcopy(base)
    c[2]["tags"] = [(x, 219 if sku == "SF-PB-340" else p, sku) for x, p, sku in c[2]["tags"]]
    oats = [k for k, i in enumerate(c[0]["items"]) if i["sku"] == "SF-OAT-500"]
    for k in oats[1:]:
        c[0]["items"][k] = {"sku": "VM-OAT-1KG", "name": "Value Oats 1kg", "brand": "ValueMart",
                            "color": [150, 150, 150], "width_cm": 12}
    draw_store(c, ROOT / "samples" / "photos" / "store_C_bay07.jpg", darken=0.9, seed=3)
    print("wrote 3 store photos to samples/photos/")


if __name__ == "__main__":
    main()
