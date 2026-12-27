"""Render example_output/contact_sheet.png (original -> fixed, verdict, issues) for the README."""
import csv
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "example_output"


def font(bold, size):
    p = f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


F, f = font(True, 22), font(False, 17)
rows = list(csv.DictReader(open(OUT / "review_queue.csv")))
skus = {r["sku"]: r for r in csv.DictReader(open(ROOT / "samples" / "skus.csv"))}
col = {"PASS": (21, 128, 61), "AUTO_FIXED": (37, 99, 235), "NEEDS_HUMAN": (180, 83, 9)}
CW, T = 620, 270
sheet = Image.new("RGB", (3 * CW, 2 * (T + 170) + 20), "white")
d = ImageDraw.Draw(sheet)
for i, r in enumerate(rows):
    x, y = (i % 3) * CW + 10, (i // 3) * (T + 170) + 10
    a = Image.open(ROOT / "samples" / "images" / skus[r["sku"]]["image_file"]).convert("RGB")
    a.thumbnail((T, T))
    sheet.paste(a, (x, y + 40))
    d.rectangle((x, y + 40, x + a.width, y + 40 + a.height), outline=(210, 210, 210))
    if r["fixed_image"]:
        b = Image.open(OUT / r["fixed_image"]).convert("RGB")
        b.thumbnail((T, T))
        d.text((x + a.width + 8, y + 40 + a.height // 2 - 14), "→", font=F, fill=(107, 114, 128))
        sheet.paste(b, (x + a.width + 36, y + 40))
        d.rectangle((x + a.width + 36, y + 40, x + a.width + 36 + b.width, y + 40 + b.height), outline=(210, 210, 210))
    d.text((x, y + 5), r["sku"], font=F, fill=(31, 41, 55))
    d.rounded_rectangle((x + 150, y + 4, x + 170 + d.textlength(r["status"], font=f), y + 32), 12, fill=col[r["status"]])
    d.text((x + 160, y + 8), r["status"], font=f, fill="white")
    codes = [c.split(":")[0] for c in r["issues"].split(" | ") if c] or ["no issues"]
    for j, c in enumerate(codes[:5]):
        d.text((x, y + T + 50 + j * 23), c, font=f, fill=(75, 85, 99))
sheet.save(OUT / "contact_sheet.png", optimize=True)
print(f"wrote {OUT / 'contact_sheet.png'}")
