"""Generate a synthetic retro whiteboard photo with sticky notes. Team, product and notes are made up.

python scripts/make_sample_board.py
"""
from __future__ import annotations

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
COL = {"yellow": (253, 224, 71), "pink": (249, 168, 212), "green": (134, 239, 172), "blue": (147, 197, 253)}
HAND = ["/usr/share/fonts/truetype/freefont/FreeSansBoldOblique.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
BOLD = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]


def font(paths, size):
    for p in paths:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

# (column, colour, lines) — the Actions column carries owner and due date the way people write them
NOTES = [
    (0, "green", ["Checkout release", "went out with", "zero rollbacks"]),
    (0, "green", ["New on-call", "rota is fairer"]),
    (0, "green", ["Design review", "caught the", "refund edge case"]),
    (0, "green", ["Pairing on the", "search bug"]),
    (1, "pink", ["Payment webhook", "failed silently", "for 2 hours"]),
    (1, "pink", ["No runbook when", "it broke at 2am"]),
    (1, "pink", ["Flaky checkout", "test blocks", "merges"]),
    (1, "pink", ["Vendor SLA", "unclear"]),
    (1, "pink", ["Too many", "meetings"]),            # the model misses this one in the sample
    (2, "yellow", ["Add retry + alert", "on payment webhook", "- PK  Fri"]),
    (2, "yellow", ["Write on-call", "runbook"]),
    (2, "yellow", ["Runbook for", "on-call!!"]),
    (2, "yellow", ["Fix flaky checkout", "test - RK", "9 Jan"]),
    (2, "yellow", ["Review vendor SLA", "- Anil", "next week"]),
    (2, "blue", ["Latency dashboard", "for checkout", "- Sana  15 Jan"]),
]


def main():
    rnd = random.Random(7)
    W, H = 1800, 1200
    img = Image.new("RGB", (W, H), (236, 238, 240))
    d = ImageDraw.Draw(img)
    for _ in range(25):  # faint marker ghosts on a used board
        x, y = rnd.randint(0, W), rnd.randint(0, H)
        d.line((x, y, x + rnd.randint(40, 200), y + rnd.randint(-20, 20)), fill=(222, 225, 228), width=3)
    hf = font(BOLD, 44)
    for i, name in enumerate(["Went well", "To improve", "Actions"]):
        d.text((i * W // 3 + 40, 40), name, font=hf, fill=(30, 41, 59))
        if i:
            d.line((i * W // 3, 30, i * W // 3 + rnd.randint(-6, 6), H - 30), fill=(71, 85, 105), width=5)
    nf = font(HAND, 22)
    slots = {0: 0, 1: 0, 2: 0}
    for col, colour, lines in NOTES:
        k = slots[col]
        slots[col] += 1
        cx = col * W // 3 + 30 + (k % 2) * 285 + rnd.randint(-10, 10)
        cy = 130 + (k // 2) * 270 + rnd.randint(-10, 10)
        note = Image.new("RGBA", (245, 225), COL[colour] + (255,))
        nd = ImageDraw.Draw(note)
        for j, line in enumerate(lines):
            nd.text((14, 26 + j * 48), line, font=nf, fill=(30, 30, 40))
        note = note.rotate(rnd.uniform(-5, 5), expand=True, resample=Image.BICUBIC)
        shadow = Image.new("RGBA", note.size, (0, 0, 0, 0))
        shadow.putalpha(note.getchannel("A").point(lambda a: 60 if a else 0))
        img.paste((120, 120, 120), (cx + 6, cy + 8), shadow.filter(ImageFilter.GaussianBlur(6)).getchannel("A"))
        img.paste(note, (cx, cy), note)
    # a phone photo: slight blur and warm light
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    out = ROOT / "samples" / "retro_board.jpg"
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, quality=88)
    print("wrote", out)


if __name__ == "__main__":
    main()
