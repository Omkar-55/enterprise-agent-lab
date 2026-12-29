"""Generate synthetic product returns: catalog images, customer return photos with drawn defects, and a
returns sheet. Products and brands are fictional.

    python scripts/make_sample_returns.py
"""
from __future__ import annotations

import csv
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
W = H = 900


def headphones(d, c=(30, 30, 35)):
    d.arc((200, 140, 700, 640), 180, 360, fill=c, width=46)
    for x in (200, 700):
        d.rounded_rectangle((x - 80, 360, x + 80, 640), 40, fill=c)
        d.rounded_rectangle((x - 50, 400, x + 50, 600), 30, fill=(90, 90, 95))


def kettle(d, c=(200, 205, 210)):
    d.rounded_rectangle((260, 260, 640, 700), 60, fill=c, outline=(120, 120, 125), width=4)
    d.polygon([(640, 320), (760, 260), (740, 300), (640, 380)], fill=c)
    d.arc((120, 300, 320, 600), 90, 270, fill=(60, 60, 60), width=26)
    d.rectangle((240, 700, 660, 740), fill=(40, 40, 40))


def backpack(d, c=(40, 80, 140)):
    d.rounded_rectangle((260, 180, 640, 760), 80, fill=c)
    d.rounded_rectangle((320, 480, 580, 700), 40, fill=tuple(min(255, v + 30) for v in c))
    d.arc((360, 100, 540, 260), 180, 360, fill=(30, 30, 30), width=20)


PRODUCTS = {"HP-ORB-200": ("Orbit ANC Headphones", "audio", 7999, headphones),
            "KT-NOR-150": ("Northwind Steel Kettle 1.5L", "home", 2499, kettle),
            "BP-ALD-30": ("Alder 30L Laptop Backpack", "bags", 3299, backpack)}


def stock(sku):
    img = Image.new("RGB", (W, H), "white")
    PRODUCTS[sku][3](ImageDraw.Draw(img))
    return img


def at_home(sku, seed, defects=(), packaging=None, tag=False):
    """A customer's photo: product on a floor or table, different light, plus defects."""
    rnd = random.Random(seed)
    bg = tuple(rnd.randint(120, 200) for _ in range(3))
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    for _ in range(25):
        x, y = rnd.randint(0, W), rnd.randint(0, H)
        d.line([(x, y), (x + rnd.randint(-200, 200), y + rnd.randint(-10, 10))], fill=tuple(rnd.randint(100, 210) for _ in range(3)), width=3)
    prod = stock(sku)
    mask = Image.eval(prod.convert("L"), lambda v: 255 if v < 250 else 0)
    img.paste(prod, (rnd.randint(-40, 40), rnd.randint(-30, 30)), mask)
    d = ImageDraw.Draw(img)
    for kind, x, y in defects:
        if kind == "scratch":
            for k in range(5):
                d.line([(x + k * 6, y), (x + 70 + k * 6, y + 30)], fill=(235, 235, 235), width=2)
        elif kind == "crack":
            pts = [(x, y)]
            for _ in range(6):
                pts.append((pts[-1][0] + rnd.randint(10, 30), pts[-1][1] + rnd.randint(-25, 25)))
            d.line(pts, fill=(10, 10, 10), width=5)
        elif kind == "dent":
            d.ellipse((x - 40, y - 25, x + 40, y + 25), fill=(90, 90, 95))
        elif kind == "stain":
            d.ellipse((x - 60, y - 40, x + 60, y + 40), fill=(120, 90, 50))
        elif kind == "missing":
            d.rectangle((x - 90, y - 140, x + 90, y + 140), fill=bg)  # an ear cup is gone
    if packaging:
        d.rectangle((680, 620, 880, 860), fill=(190, 150, 100), outline=(120, 90, 60), width=4)
        d.text((700, 700), "OPENED" if packaging == "opened" else "SEALED", fill=(60, 40, 20))
    if tag:
        d.rectangle((150, 150, 230, 200), fill="white", outline=(0, 0, 0), width=2)
    return img.filter(ImageFilter.GaussianBlur(0.5))


def main():
    (ROOT / "samples" / "catalog").mkdir(parents=True, exist_ok=True)
    (ROOT / "samples" / "photos").mkdir(parents=True, exist_ok=True)
    for sku in PRODUCTS:
        stock(sku).save(ROOT / "samples" / "catalog" / f"{sku}.jpg", quality=90)
    P = ROOT / "samples" / "photos"
    at_home("BP-ALD-30", 1, packaging="opened", tag=True).save(P / "RET-501_1.jpg", quality=88)
    at_home("HP-ORB-200", 2, defects=[("scratch", 560, 450)], packaging="opened").save(P / "RET-502_1.jpg", quality=88)
    at_home("KT-NOR-150", 3, defects=[("dent", 450, 450), ("crack", 300, 600)]).save(P / "RET-503_1.jpg", quality=88)
    at_home("KT-NOR-150", 4).save(P / "RET-504_1.jpg", quality=88)  # ordered headphones, returned a kettle
    stock("HP-ORB-200").resize((860, 860)).save(P / "RET-505_1.jpg", quality=85)  # the catalog photo, resubmitted
    at_home("HP-ORB-200", 6, defects=[("missing", 700, 500)]).save(P / "RET-506_1.jpg", quality=88)
    rows = [
        ("RET-501", "ORD-9001", "BP-ALD-30", "2026-12-10", "changed my mind", "2026-12-20", "RET-501_1.jpg"),
        ("RET-502", "ORD-9002", "HP-ORB-200", "2026-12-05", "changed my mind", "2026-12-19", "RET-502_1.jpg"),
        ("RET-503", "ORD-9003", "KT-NOR-150", "2026-12-12", "damaged in transit", "2026-12-14", "RET-503_1.jpg"),
        ("RET-504", "ORD-9004", "HP-ORB-200", "2026-12-08", "defective", "2026-12-21", "RET-504_1.jpg"),
        ("RET-505", "ORD-9005", "HP-ORB-200", "2026-12-11", "defective", "2026-12-22", "RET-505_1.jpg"),
        ("RET-506", "ORD-9006", "HP-ORB-200", "2026-10-20", "changed my mind", "2026-12-23", "RET-506_1.jpg"),
    ]
    with (ROOT / "samples" / "returns.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["return_id", "order_id", "sku", "order_date", "reason", "return_date", "photos"])
        w.writerows(rows)
    with (ROOT / "samples" / "products.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sku", "name", "category", "price_inr"])
        for sku, (name, cat, price, _) in PRODUCTS.items():
            w.writerow([sku, name, cat, price])
    print("wrote 3 catalog images, 6 return photos, returns.csv, products.csv")


if __name__ == "__main__":
    main()
