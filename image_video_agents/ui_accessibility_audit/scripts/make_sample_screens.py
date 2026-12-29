"""Draw two synthetic mobile screens of a fictional banking app and record every UI element's
box, the way a vision model would report it. Screen A has common accessibility defects; screen B
is the fixed version.

    python scripts/make_sample_screens.py
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H = 780, 1688  # 390x844 pt at 2x


def font(size, bold=False):
    p = f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


class Screen:
    def __init__(self):
        self.img = Image.new("RGB", (W, H), (255, 255, 255))
        self.d = ImageDraw.Draw(self.img)
        self.els = []

    def add(self, kind, box, label="", **flags):
        x0, y0, x1, y1 = box
        self.els.append({"id": len(self.els) + 1, "kind": kind, "label": label,
                         "box": [round(y0 / H * 1000), round(x0 / W * 1000), round(y1 / H * 1000), round(x1 / W * 1000)],
                         "has_visible_label": flags.get("has_visible_label", True),
                         "icon_only": flags.get("icon_only", False),
                         "state_by_color_only": flags.get("state_by_color_only", False)})

    def text(self, xy, s, size, color, kind="text", bold=False, pad=6):
        f = font(size, bold)
        w = self.d.textlength(s, font=f)
        self.d.text(xy, s, font=f, fill=color)
        self.add(kind, (xy[0] - pad, xy[1] - pad, xy[0] + w + pad, xy[1] + size * 1.2 + pad), s)


def screen(fixed: bool) -> Screen:
    s = Screen()
    d = s.d
    d.rectangle((0, 0, W, 150), fill=(18, 52, 110))
    s.text((40, 70), "Sign in to Northwind Bank", 36, (255, 255, 255), "heading", bold=True)
    # close button
    if fixed:
        d.ellipse((690, 50, 778, 138), fill=(18, 52, 110))
        d.text((716, 66), "✕", font=font(44, True), fill=(255, 255, 255))
        s.add("button", (690, 50, 778, 138), "Close", icon_only=True)
    else:
        d.text((728, 74), "✕", font=font(26, True), fill=(255, 255, 255))
        s.add("button", (722, 70, 762, 110), "", icon_only=True)

    y = 240
    for name, ph in (("Customer ID", "e.g. 1029384756"), ("Password", "Password")):
        if fixed:
            s.text((50, y), name, 30, (40, 40, 40), "label", bold=True)
            y += 56
        d.rounded_rectangle((40, y, 740, y + 110), 16, outline=(110, 110, 110) if fixed else (205, 205, 205), width=3)
        ph_color = (110, 110, 110) if fixed else (175, 175, 175)
        d.text((70, y + 36), ph, font=font(32), fill=ph_color)
        s.add("input", (40, y, 740, y + 110), ph if not fixed else name, has_visible_label=fixed)
        f = font(32)
        s.els.append({"id": len(s.els) + 1, "kind": "placeholder", "label": ph,
                      "box": [round((y + 30) / H * 1000), round(64 / W * 1000), round((y + 80) / H * 1000),
                              round((76 + d.textlength(ph, font=f)) / W * 1000)],
                      "has_visible_label": True, "icon_only": False, "state_by_color_only": False})
        y += 160

    # error state on the password field
    if fixed:
        s.text((50, y - 30), "⚠ Password is incorrect. 2 tries left.", 28, (170, 20, 20), "error")
        y += 40
    else:
        d.rounded_rectangle((40, y - 160, 740, y - 50), 16, outline=(230, 60, 60), width=3)
        s.els[-2]["state_by_color_only"] = True  # the password input: error shown by red border only

    link_color = (18, 90, 200) if fixed else (150, 185, 235)
    s.text((50, y + 10), "Forgot password?", 28 if fixed else 22, link_color, "link", pad=30 if fixed else 6)
    y += 120
    btn_h = 120 if fixed else 76
    d.rounded_rectangle((40, y, 740, y + btn_h), 18, fill=(18, 52, 110))
    d.text((300, y + btn_h / 2 - 22), "Sign in", font=font(40, True), fill=(255, 255, 255))
    s.add("button", (40, y, 740, y + btn_h), "Sign in")
    y += btn_h + 60
    s.text((50, y), "Need help? Call 1800 000 0000", 26, (90, 90, 90) if fixed else (185, 185, 185), "text")
    return s


def main():
    out = {}
    for name, fixed in (("signin_A.png", False), ("signin_B.png", True)):
        s = screen(fixed)
        s.img.save(ROOT / "samples" / name)
        out[name] = {"screen": "Sign in", "elements": s.els}
    (ROOT / "samples" / "mock_elements.json").write_text(json.dumps({
        "_note": "What a vision model would report for each screen, written by the generator from what it drew.", **out},
        indent=1, ensure_ascii=False))
    print("wrote samples/signin_A.png, samples/signin_B.png, samples/mock_elements.json")


if __name__ == "__main__":
    main()
