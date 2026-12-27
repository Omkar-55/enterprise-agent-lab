"""Generate a small synthetic catalog: a SKU sheet plus product images with
realistic, deliberate problems. Brands and products are fictional.

    python scripts/make_sample_catalog.py
"""
from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "samples" / "images"


def font(size):
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/Library/Fonts/Arial Bold.ttf",
              "C:/Windows/Fonts/arialbd.ttf"]:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def canvas(w, h, bg=(255, 255, 255)):
    im = Image.new("RGB", (w, h), bg)
    return im, ImageDraw.Draw(im)


def shade(color, k):
    return tuple(max(0, min(255, int(c * k))) for c in color)


def mug(d, cx, cy, s, color):
    d.rounded_rectangle((cx - s, cy - s * 1.1, cx + s * 0.8, cy + s * 1.1), int(s * 0.12), fill=color)
    d.rectangle((cx - s, cy - s * 1.1, cx - s * 0.6, cy + s * 1.1), fill=shade(color, 0.8))
    d.ellipse((cx + s * 0.55, cy - s * 0.6, cx + s * 1.35, cy + s * 0.6), outline=color, width=int(s * 0.16))
    d.ellipse((cx - s, cy - s * 1.25, cx + s * 0.8, cy - s * 0.95), fill=shade(color, 0.6))


def tshirt(d, cx, cy, s, color):
    pts = [(cx - s * .45, cy - s), (cx - s * 1.1, cy - s * .55), (cx - s * .85, cy - s * .1), (cx - s * .6, cy - s * .3),
           (cx - s * .6, cy + s), (cx + s * .6, cy + s), (cx + s * .6, cy - s * .3), (cx + s * .85, cy - s * .1),
           (cx + s * 1.1, cy - s * .55), (cx + s * .45, cy - s)]
    d.polygon(pts, fill=color)
    d.chord((cx - s * .3, cy - s * 1.15, cx + s * .3, cy - s * .75), 0, 180, fill=(255, 255, 255))
    d.line([(cx - s * .6, cy - s * .3), (cx - s * .6, cy + s)], fill=shade(color, .7), width=6)


def bottle(d, cx, cy, s, color):
    d.rounded_rectangle((cx - s * .45, cy - s * .9, cx + s * .45, cy + s * 1.3), int(s * .25), fill=color)
    d.rectangle((cx - s * .25, cy - s * 1.25, cx + s * .25, cy - s * .85), fill=(60, 60, 60))
    d.rectangle((cx - s * .45, cy - s * .2, cx - s * .25, cy + s * 1.1), fill=shade(color, 1.25))


def sneaker(d, cx, cy, s, color):
    d.polygon([(cx - s * 1.3, cy + s * .2), (cx - s * 1.2, cy - s * .35), (cx - s * .2, cy - s * .55),
               (cx + s * .4, cy - s * .1), (cx + s * 1.3, cy + s * .05), (cx + s * 1.35, cy + s * .3)], fill=color,
              outline=(150, 150, 150))
    d.rectangle((cx - s * 1.35, cy + s * .3, cx + s * 1.4, cy + s * .5), fill=(70, 70, 70))
    for i in range(4):
        d.line([(cx - s * .5 + i * s * .2, cy - s * .45), (cx - s * .3 + i * s * .2, cy - s * .2)], fill=(90, 90, 90), width=8)


def headphones(d, cx, cy, s, color):
    d.arc((cx - s, cy - s * 1.1, cx + s, cy + s * .8), 180, 360, fill=color, width=int(s * .14))
    for sx in (-1, 1):
        d.rounded_rectangle((cx + sx * s - s * .28, cy - s * .1, cx + sx * s + s * .28, cy + s * .75), int(s * .15), fill=color)
        d.rounded_rectangle((cx + sx * s - s * .18, cy, cx + sx * s + s * .18, cy + s * .65), int(s * .1), fill=shade(color, 1.6))


def lamp(d, cx, cy, s, color):
    d.polygon([(cx - s * .5, cy - s), (cx + s * .5, cy - s), (cx + s * .85, cy - s * .2), (cx - s * .85, cy - s * .2)], fill=color)
    d.rectangle((cx - s * .05, cy - s * .2, cx + s * .05, cy + s * .9), fill=(90, 90, 90))
    d.ellipse((cx - s * .5, cy + s * .8, cx + s * .5, cy + s * 1.05), fill=(90, 90, 90))


SKUS = [
    # sku, title, brand, category, color, material, channel, file, size, bg, drawer, draw_color, scale, offset, extra
    ("MUG-1001", "Northwind Stoneware Coffee Mug 350 ml", "Northwind Home", "Kitchen > Drinkware", "red", "stoneware",
     "marketplace", "mug_red.jpg", (2000, 2000), (255, 255, 255), mug, (198, 32, 44), 700, (-120, 0), None),
    ("TEE-2014", "Kestrel Basics Crew Neck T-Shirt", "Kestrel Basics", "Apparel > Men > T-Shirts", "navy", "cotton",
     "marketplace", "tee_navy.jpg", (2400, 1600), (255, 255, 255), tshirt, (26, 38, 92), 380, (-500, 150), None),
    ("BTL-0207", "Alder Steel Water Bottle 750 ml", "Alder Outdoors", "Sports > Hydration", "black", "stainless steel",
     "marketplace", "bottle_black.jpg", (2000, 2000), (255, 255, 255), bottle, (40, 150, 70), 720, (0, 0), None),
    ("SNK-3300", "Kestrel Court Low Sneaker", "Kestrel Basics", "Footwear > Sneakers", "white", "canvas",
     "marketplace", "sneaker_white.jpg", (2000, 2000), (205, 208, 212), sneaker, (250, 250, 250), 700, (0, 0), None),
    ("HPH-0909", "Best Ever Orbit Wireless Headphones", "Orbit Audio", "Electronics > Headphones", "black", "plastic",
     "marketplace", "headphones_black.jpg", (2000, 2000), (255, 255, 255), headphones, (30, 30, 30), 640, (0, 0), "badge"),
    ("LMP-0005", "Alder Desk Lamp with Linen Shade", "Alder Outdoors", "Home > Lighting", "beige", "linen",
     "own_site", "lamp_beige.jpg", (600, 600), (255, 255, 255), lamp, (222, 200, 160), 230, (0, 0), "blur"),
]


def main() -> None:
    IMG.mkdir(parents=True, exist_ok=True)
    rows = []
    for (sku, title, brand, cat, color, mat, ch, fn, size, bg, drawer, dcol, scale, off, extra) in SKUS:
        im, d = canvas(*size, bg)
        cx, cy = size[0] // 2 + off[0], size[1] // 2 + off[1]
        drawer(d, cx, cy, scale, dcol)
        if extra == "badge":
            d.ellipse((1380, 120, 1880, 620), fill=(220, 38, 38))
            d.text((1460, 300), "50% OFF", font=font(90), fill=(255, 255, 255))
        if extra == "blur":
            im = im.filter(ImageFilter.GaussianBlur(6))
        im.save(IMG / fn, "JPEG", quality=88)
        rows.append({"sku": sku, "title": title, "brand": brand, "category": cat, "color": color, "material": mat,
                     "channel": ch, "image_file": fn})
    with (ROOT / "samples" / "skus.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} SKUs to samples/skus.csv and images to {IMG}")


if __name__ == "__main__":
    main()
