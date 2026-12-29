"""Generate two synthetic 15-second vertical video ads for a fictional mutual fund, plus a scripted
mock of what a vision model reports on each scene. Brand and fund are made up.

    python scripts/make_sample_ads.py   ->  samples/ad_A.mp4 (breaks rules), samples/ad_B.mp4 (compliant)
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H, FPS, DUR = 720, 1280, 10, 15
DISCLAIMER = "Mutual fund investments are subject to market risks, read all scheme related documents carefully."


def font(size, bold=True):
    p = f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def wrap(d, text, f, max_w):
    lines, cur = [], ""
    for word in text.split():
        test = (cur + " " + word).strip()
        if d.textlength(test, font=f) > max_w and cur:
            lines.append(cur)
            cur = word
        else:
            cur = test
    return lines + [cur]


def put(d, boxes, text, y, size, kind, color=(255, 255, 255), bold=True, max_w=W - 80):
    """Draw centred, wrapped text and record its box on the 0-1000 grid, the way a model reports it."""
    f = font(size, bold)
    lines = wrap(d, text, f, max_w)
    top = y
    widest = 0
    for ln in lines:
        w = d.textlength(ln, font=f)
        widest = max(widest, w)
        d.text(((W - w) / 2, y), ln, font=f, fill=color)
        y += int(size * 1.25)
    x0 = (W - widest) / 2
    boxes.append({"text": text, "kind": kind, "line_height": round(size / H * 1000, 1),
                  "box": [round(top / H * 1000), round(x0 / W * 1000), round(y / H * 1000), round((x0 + widest) / W * 1000)]})
    return y


def bg(d, top, bottom):
    for y in range(H):
        k = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(top[i] * (1 - k) + bottom[i] * k) for i in range(3)))


def logo(d, cx, cy):
    pts = []
    import math
    for i in range(10):
        r = 70 if i % 2 == 0 else 30
        a = math.pi / 2 + i * math.pi / 5
        pts.append((cx + r * math.cos(a), cy - r * math.sin(a)))
    d.polygon(pts, fill=(250, 200, 40))
    d.text((cx - d.textlength("NORTHSTAR FUNDS", font=font(40)) / 2, cy + 90), "NORTHSTAR FUNDS", font=font(40), fill="white")
    return [round((cy - 75) / H * 1000), round((cx - 230) / W * 1000), round((cy + 140) / H * 1000), round((cx + 230) / W * 1000)]


def scene(ad: str, t: float):
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    boxes, logo_box = [], None
    if t < 4:
        bg(d, (20, 60, 120), (10, 120, 140))
        d.ellipse((160, 650, 560, 1050), fill=(255, 220, 160))  # sun / lifestyle shape
        put(d, boxes, "Grow your savings", 300, 74, "headline")
        put(d, boxes, "Northstar Flexi Saver Fund", 520, 34, "other", bold=False)
    elif t < 8:
        bg(d, (90, 20, 110), (200, 60, 90))
        if ad == "A":
            put(d, boxes, "Up to 12% returns", 380, 80, "claim")
            put(d, boxes, "Risk-free growth for your family", 640, 46, "claim")
        else:
            put(d, boxes, "Up to 12% returns*", 380, 80, "claim")
            put(d, boxes, "Built for long-term goals", 640, 46, "claim")
            put(d, boxes, "*Fund's 5-year CAGR to Nov 2026. Past performance may not be sustained in future.",
                1120, 26, "footnote", bold=False)
    elif t < (11 if ad == "B" else 12):
        bg(d, (240, 240, 235), (210, 220, 230))
        d.rounded_rectangle((110, 420, 610, 860), 30, fill=(30, 90, 160))
        put(d, boxes, "Start a SIP from Rs 500/month", 520, 50, "claim", max_w=440)
    else:
        bg(d, (8, 22, 50), (8, 22, 50))
        if t >= 12:
            logo_box = logo(d, W // 2, 420)
        if ad == "A" and t >= 13.5:
            put(d, boxes, DISCLAIMER, 1180, 15, "disclaimer", color=(170, 170, 170), bold=False)  # tiny, 1.5 s
        if ad == "B":
            put(d, boxes, DISCLAIMER, 900, 40, "disclaimer", bold=False)  # readable, 4 s
    return img, boxes, logo_box


def main():
    mock = {}
    for ad in ("A", "B"):
        out = ROOT / "samples" / f"ad_{ad}.mp4"
        proc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                 "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                                 "-crf", "26", str(out)], stdin=subprocess.PIPE)
        scenes, last = [], None
        for i in range(DUR * FPS):
            t = i / FPS
            img, boxes, lb = scene(ad, t)
            proc.stdin.write(img.tobytes())
            key = json.dumps([boxes, lb])
            if key != last:
                scenes.append({"start_s": t, "texts": boxes, "logo_visible": lb is not None, "logo_box": lb or []})
                last = key
        proc.stdin.close()
        proc.wait()
        for a, b in zip(scenes, scenes[1:]):
            a["end_s"] = b["start_s"]
        scenes[-1]["end_s"] = DUR
        mock[out.name] = scenes
    (ROOT / "samples" / "mock_scenes.json").write_text(json.dumps({
        "_note": "Scripted mock: what a vision model would report for any frame inside each scene. "
                 "Written by the generator from what it drew, so mock runs test the rules, not the model.",
        **mock}, indent=1))
    print("wrote samples/ad_A.mp4, samples/ad_B.mp4 and samples/mock_scenes.json")


if __name__ == "__main__":
    main()
