"""Generate synthetic motor claims: a claims sheet plus side-view car photos with drawn damage,
EXIF capture dates, and deliberate fraud and quality signals. Everything is fictional.

    python scripts/make_sample_claims.py
"""
from __future__ import annotations

import csv
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
PH = ROOT / "samples" / "photos"
W, H = 1400, 800
KEY = (255, 0, 255)

# Part regions on the side-view car (x0, y0, x1, y1). Front of the car is on the left.
PARTS = {
    "front_bumper": (140, 470, 300, 560),
    "headlamp": (150, 410, 240, 455),
    "front_door": (520, 330, 780, 540),
    "rear_door": (790, 330, 1030, 540),
    "rear_bumper": (1120, 470, 1270, 560),
    "tail_lamp": (1180, 400, 1265, 450),
    "wheel": (300, 500, 460, 660),
}


def car(color, seed=0):
    img = Image.new("RGB", (W, H), KEY)  # keyed background, replaced by scene()
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((140, 380, 1270, 570), 40, fill=color)  # body
    d.polygon([(420, 380), (540, 250), (1000, 250), (1110, 380)], fill=color)  # cabin
    d.polygon([(450, 375), (550, 270), (770, 270), (770, 375)], fill=(150, 190, 215))  # windows
    d.polygon([(790, 375), (790, 270), (990, 270), (1080, 375)], fill=(150, 190, 215))
    d.line([(785, 330), (785, 560)], fill=tuple(max(0, c - 50) for c in color), width=4)  # door seam
    d.line([(515, 330), (515, 560)], fill=tuple(max(0, c - 50) for c in color), width=4)
    d.rectangle((150, 410, 240, 455), fill=(250, 245, 200))  # headlamp
    d.rectangle((1180, 400, 1265, 450), fill=(200, 40, 40))  # tail lamp
    for cx in (380, 1050):
        d.ellipse((cx - 80, 500, cx + 80, 660), fill=(30, 30, 30))
        d.ellipse((cx - 40, 540, cx + 40, 620), fill=(160, 160, 160))
    d.rectangle((560, 345, 600, 355), fill=(60, 60, 60))  # door handles
    d.rectangle((830, 345, 870, 355), fill=(60, 60, 60))
    return img


def damage(img, part, severity, seed=0):
    rnd = random.Random(seed)
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = PARTS[part]
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    r = {"minor": 18, "moderate": 45, "severe": 80}[severity]
    if severity != "minor":
        pts = [(cx + rnd.randint(-r, r), cy + rnd.randint(-r // 2, r // 2)) for _ in range(9)]
        d.polygon(pts, fill=(55, 55, 60))  # dent shadow
    for _ in range({"minor": 4, "moderate": 8, "severe": 14}[severity]):
        sx, sy = cx + rnd.randint(-r, r), cy + rnd.randint(-r // 2, r // 2)
        d.line([(sx, sy), (sx + rnd.randint(-r, r), sy + rnd.randint(-12, 12))], fill=(235, 235, 235), width=3)


def scene(car_img, seed):
    """Every real claim photo has its own place, light and framing: vary background, scale and position."""
    rnd = random.Random(seed * 7 + 3)
    top = tuple(rnd.randint(90, 230) for _ in range(3))
    bottom = tuple(rnd.randint(40, 150) for _ in range(3))
    bg = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(bg)
    horizon = rnd.randint(380, 560)
    for y in range(H):
        c = top if y < horizon else bottom
        k = 0.75 + 0.25 * (y / H)
        d.line([(0, y), (W, y)], fill=tuple(int(v * k) for v in c))
    for _ in range(rnd.randint(2, 6)):  # buildings, poles, other cars in the background
        x = rnd.randint(0, W)
        bw, bh = rnd.randint(40, 260), rnd.randint(60, 300)
        d.rectangle((x, horizon - bh, x + bw, horizon), fill=tuple(rnd.randint(60, 200) for _ in range(3)))
    scale = rnd.uniform(0.72, 0.95)
    c = car_img.resize((int(W * scale), int(H * scale)))
    px = c.load()
    mask = Image.new("L", c.size, 0)
    mp = mask.load()
    for y in range(c.height):
        for x in range(c.width):
            r, g, b = px[x, y]
            if not (r > 200 and g < 80 and b > 200):
                mp[x, y] = 255
    ox, oy = rnd.randint(0, W - c.width), rnd.randint(int(H * 0.05), H - c.height)
    bg.paste(c, (ox, oy), mask)
    return bg


def save(img, name, taken: str | None, software: str | None = None, quality=88):
    exif = Image.Exif()
    if taken:
        exif[0x0110] = "DemoPhone 12"  # Model
        exif[0x8769] = {0x9003: taken}  # ExifIFD: DateTimeOriginal
    if software:
        exif[0x0131] = software
    img.save(PH / name, "JPEG", quality=quality, exif=exif)


def main():
    PH.mkdir(parents=True, exist_ok=True)
    white, red, grey = (238, 238, 236), (180, 30, 35), (120, 125, 130)

    a = car(white); damage(a, "rear_bumper", "minor", 1); a = scene(a, 1)
    save(a, "CLM-1001_1.jpg", "2026:12:10 18:22:05")

    b = car(grey); damage(b, "front_door", "moderate", 2)
    b2 = scene(b.crop((380, 200, 1100, 650)).resize((W, H)), 9)  # close-up of the same damage
    b = scene(b, 2)
    save(b, "CLM-1002_1.jpg", "2026:12:12 09:05:41")
    save(b2, "CLM-1002_2.jpg", "2026:12:12 09:06:10")

    # Reused photo: CLM-1001's photo, resized and re-saved, submitted on another policy.
    reused = Image.open(PH / "CLM-1001_1.jpg").resize((1280, 731)).filter(ImageFilter.SHARPEN)
    save(reused, "CLM-1003_1.jpg", "2026:12:18 11:40:00")

    # Photo taken before the reported incident date, and edited.
    c = car(white); damage(c, "front_bumper", "severe", 4); damage(c, "headlamp", "moderate", 5); c = scene(c, 4)
    save(c, "CLM-1004_1.jpg", "2026:11:28 16:10:00", software="PhotoEditor Pro 7")

    # Unusable: dark and blurred.
    e = car(grey); damage(e, "rear_door", "moderate", 6); e = scene(e, 6)
    e = e.filter(ImageFilter.GaussianBlur(9)).point(lambda v: int(v * 0.35))
    save(e, "CLM-1005_1.jpg", "2026:12:20 21:55:12")

    # Vehicle colour does not match the policy.
    f = car(red); damage(f, "rear_bumper", "moderate", 7); damage(f, "tail_lamp", "severe", 8); f = scene(f, 8)
    save(f, "CLM-1006_1.jpg", "2026:12:21 13:02:30")

    rows = [
        ("CLM-1001", "POL-55102", "2026-12-10", "white", "rear_bumper", 5000, "CLM-1001_1.jpg"),
        ("CLM-1002", "POL-55218", "2026-12-12", "grey", "front_door;rear_door;front_bumper", 85000, "CLM-1002_1.jpg;CLM-1002_2.jpg"),
        ("CLM-1003", "POL-55390", "2026-12-18", "white", "rear_bumper", 9000, "CLM-1003_1.jpg"),
        ("CLM-1004", "POL-55411", "2026-12-15", "white", "front_bumper;headlamp", 26000, "CLM-1004_1.jpg"),
        ("CLM-1005", "POL-55467", "2026-12-20", "grey", "rear_door", 14000, "CLM-1005_1.jpg"),
        ("CLM-1006", "POL-55502", "2026-12-21", "white", "rear_bumper;tail_lamp", 18000, "CLM-1006_1.jpg"),
    ]
    with (ROOT / "samples" / "claims.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["claim_id", "policy_id", "incident_date", "vehicle_color", "claimed_parts", "claimed_amount", "photos"])
        w.writerows(rows)
    print(f"wrote {len(rows)} claims and {len(list(PH.glob('*.jpg')))} photos")


if __name__ == "__main__":
    main()
