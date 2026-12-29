"""Render synthetic webinar recordings (a made-up company, "Northwind Analytics"), plus ground truth.

Layout: slides on the left, a speaker tile (an initials avatar, not a person) and the attendee chat on the
right. Each recording scripts slides, some of which must not be published: an internal-only roadmap, a
slide marked confidential, a desktop notification that pops up over the slides with a colleague's message.

    python scripts/make_sample_webinars.py     # writes samples/webinars/*.mp4 and samples/ground_truth.json
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H, FPS = 1280, 720, 10
SLIDE = (20, 60, 980, 600)          # x0, y0, x1, y1 of the shared screen
SPEAKER = (1000, 60, 1260, 250)
CHAT = (1000, 270, 1260, 700)
TOAST = (650, 500, 970, 590)        # where a desktop notification appears, inside the shared screen


def font(size, bold=False):
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/System/Library/Fonts/Supplemental/Arial.ttf", "C:/Windows/Fonts/arial.ttf"]:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


@dataclass
class Slide:
    title: str
    bullets: list[str] = field(default_factory=list)
    footer: str = "Northwind Analytics · Customer webinar"
    section: bool = False              # a section divider slide
    accent: tuple = (37, 99, 235)
    marking: str = ""                  # e.g. "INTERNAL ONLY - DO NOT DISTRIBUTE", drawn as a band
    builds: int = 0                    # bullets appear one by one over the slide's time
    marking_colour: tuple = (220, 38, 38)
    restricted: bool = False           # must not be published even with no band (e.g. a footer marking)
    red_chart: bool = False            # a big red bar chart (not a marking)


@dataclass
class Webinar:
    name: str
    timeline: list[tuple[float, Slide]]          # (start_s, slide); a slide object may appear twice
    seconds: float = 60
    toasts: list[tuple[float, float, str, str]] = field(default_factory=list)   # (start, end, sender, text)
    chat: list[tuple[float, str, str]] = field(default_factory=list)            # (t, first name, message)


F, FB, FT, FS = font(22), font(22, True), font(38, True), font(15)


def draw_slide(s: Slide, frac: float) -> Image.Image:
    w, h = SLIDE[2] - SLIDE[0], SLIDE[3] - SLIDE[1]
    img = Image.new("RGB", (w, h), (255, 255, 255) if not s.section else s.accent)
    d = ImageDraw.Draw(img)
    if s.section:
        d.text((60, h // 2 - 30), s.title, font=font(44, True), fill="white")
    else:
        d.rectangle([0, 0, w, 8], fill=s.accent)
        d.text((48, 40), s.title, font=FT, fill=(17, 24, 39))
        shown = len(s.bullets) if not s.builds else max(1, min(len(s.bullets), int(frac * len(s.bullets)) + 1))
        for i, b in enumerate(s.bullets[:shown]):
            d.ellipse([52, 132 + i * 52, 64, 144 + i * 52], fill=s.accent)
            d.text((80, 122 + i * 52), b, font=F, fill=(55, 65, 81))
    if s.red_chart:
        for i, v in enumerate((0.9, 0.7, 0.5)):
            d.rectangle([480, 150 + i * 70, 480 + int(420 * v), 200 + i * 70], fill=(220, 38, 38))
    if s.marking:
        d.rectangle([0, h - 64, w, h - 34], fill=s.marking_colour)
        d.text((20, h - 60), s.marking, font=font(18, True), fill="white")
    d.text((20, h - 26), s.footer, font=FS, fill=(156, 163, 175) if not s.section else (220, 230, 255))
    return img


def frame(wb: Webinar, t: float) -> Image.Image:
    img = Image.new("RGB", (W, H), (30, 33, 40))
    d = ImageDraw.Draw(img)
    d.text((20, 16), f"Northwind Live · {wb.name}", font=font(18, True), fill=(230, 230, 235))
    d.ellipse([1236, 20, 1250, 34], fill=(239, 68, 68))
    k = max(i for i, (s0, _) in enumerate(wb.timeline) if s0 <= t)
    s0, slide = wb.timeline[k]
    s1 = wb.timeline[k + 1][0] if k + 1 < len(wb.timeline) else wb.seconds
    img.paste(draw_slide(slide, (t - s0) / max(0.1, s1 - s0)), SLIDE[:2])
    for a, b, sender, text in wb.toasts:
        if a <= t < b:
            d.rounded_rectangle(TOAST, 10, fill=(250, 250, 252), outline=(156, 163, 175), width=2)
            d.text((TOAST[0] + 14, TOAST[1] + 10), sender, font=font(16, True), fill=(17, 24, 39))
            d.text((TOAST[0] + 14, TOAST[1] + 38), text, font=font(15), fill=(55, 65, 81))
    d.rounded_rectangle(SPEAKER, 10, fill=(55, 65, 81))
    d.ellipse([1090, 95, 1170, 175], fill=(99, 102, 241))
    d.text((1108, 118), "PR", font=font(30, True), fill="white")
    d.text((1012, 216), "Host · Northwind", font=FS, fill=(209, 213, 219))
    d.rounded_rectangle(CHAT, 10, fill=(17, 24, 39))
    d.text((1012, 280), "Chat", font=font(16, True), fill=(229, 231, 235))
    msgs = [m for m in wb.chat if m[0] <= t][-8:]
    for i, (_, who, msg) in enumerate(msgs):
        d.text((1012, 312 + i * 46), who, font=font(14, True), fill=(147, 197, 253))
        d.text((1012, 330 + i * 46), msg[:30], font=font(14), fill=(209, 213, 219))
    return img


def render(wb: Webinar, out: Path) -> dict:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required")
    out.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                             "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "24", str(out)],
                            stdin=subprocess.PIPE)
    for i in range(int(wb.seconds * FPS)):
        proc.stdin.write(frame(wb, i / FPS).tobytes())
    proc.stdin.close()
    proc.wait()
    return truth(wb)


def truth(wb: Webinar) -> dict:
    segs = []
    for k, (s0, s) in enumerate(wb.timeline):
        s1 = wb.timeline[k + 1][0] if k + 1 < len(wb.timeline) else wb.seconds
        segs.append({"start": s0, "end": s1, "title": s.title, "section": s.section, "internal": bool(s.marking) or s.restricted})
    cuts = [{"start": a["start"], "end": a["end"], "reason": "marked slide"} for a in segs if a["internal"]]
    cuts += [{"start": a, "end": b, "reason": "notification"} for a, b, _, _ in wb.toasts]
    unique = []
    for _, s in wb.timeline:
        if s.title not in unique:
            unique.append(s.title)
    return {"segments": segs, "unique_slides": len(unique), "cuts": sorted(cuts, key=lambda c: c["start"]),
            "chapters": [a["title"] for a in segs if a["section"] and not a["internal"]]}


INTRO = Slide("Northwind Live: forecasting with less guesswork", section=True)
AGENDA = Slide("Agenda", ["Why forecasts miss", "What changed in v5", "Live walkthrough", "Q&A"])
S1 = Slide("Why forecasts miss", section=True, accent=(14, 116, 144))
MISS = Slide("Three reasons forecasts miss", ["Promotions are not in the history", "Stock-outs look like low demand",
                                               "New products have no history"], builds=1)
S2 = Slide("What changed in v5", section=True, accent=(124, 58, 237))
V5 = Slide("v5 at a glance", ["Promotion calendar as an input", "Stock-out correction", "Cold-start from similar items"])
ROADMAP = Slide("Roadmap: next two quarters", ["Q1: supplier lead-time model", "Q2: pricing what-ifs", "Q2: partner beta (3 accounts)"],
                marking="INTERNAL ONLY - DO NOT DISTRIBUTE", accent=(220, 38, 38))
PRICING = Slide("Pricing for 2027", ["Per-site licence goes up 8%", "Volume tiers from 50 sites"],
                marking="CONFIDENTIAL - DRAFT", accent=(220, 38, 38))
S3 = Slide("Q&A", section=True, accent=(5, 150, 105))
THANKS = Slide("Thank you", ["Recording and slides go out this week", "Questions: the chat stays open"])

SAMPLES = [
    Webinar("Forecasting v5 launch", seconds=60, timeline=[
        (0, INTRO), (4, AGENDA), (10, S1), (13, MISS), (22, S2), (25, V5), (33, ROADMAP), (39, V5), (44, S3), (50, THANKS)],
        toasts=[(27, 31, "Dev · direct message", "can you send me the Q1 numbers?")],
        chat=[(6, "Asha", "Is this being recorded?"), (15, "Marco", "stock-outs are our biggest issue"),
              (35, "Lena", "when is the partner beta?"), (47, "Tomas", "thanks, very useful")]),
    Webinar("Pricing briefing", seconds=36, timeline=[(0, INTRO), (4, AGENDA), (9, PRICING), (17, V5), (25, S3), (30, THANKS)],
            chat=[(12, "Ravi", "will existing customers move?")]),
]


def main() -> int:
    gt = {}
    for k, wb in enumerate(SAMPLES, 1):
        name = f"webinar_{k:02d}"
        gt[name] = render(wb, ROOT / "samples" / "webinars" / f"{name}.mp4")
        print(name, gt[name]["unique_slides"], "slides; cuts", [(c["start"], c["end"], c["reason"]) for c in gt[name]["cuts"]])
    (ROOT / "samples" / "ground_truth.json").write_text(json.dumps(gt, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
