"""Slide contact sheet with keep/cut stamps, report.md with cuts and chapters, edit list JSON."""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .publish import PublishResult, write_published


def _font(size, bold=False):
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/System/Library/Fonts/Supplemental/Arial.ttf", "C:/Windows/Fonts/arial.ttf"]:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def ts(t: float) -> str:
    t = int(round(t))
    return f"{t // 60:02d}:{t % 60:02d}"


def contact_sheet(r: PublishResult, png: Path, cols: int = 4) -> Path:
    tw, th = 320, 180
    items = [(s, Image.open(s.png).convert("RGB").resize((tw, th))) for s in r.slides]
    for k, ov in enumerate(r.scan.overlays):
        items.append((None, Image.fromarray(ov.frame).resize((tw, th))))
    rows = (len(items) + cols - 1) // cols
    out = Image.new("RGB", (cols * (tw + 14) + 14, 50 + rows * (th + 44)), "white")
    d = ImageDraw.Draw(out)
    d.text((14, 12), f"{r.recording} · verdict {r.verdict}", font=_font(18, True), fill=(17, 24, 39))
    for i, (s, im) in enumerate(items):
        x, y = 14 + (i % cols) * (tw + 14), 50 + (i // cols) * (th + 44)
        out.paste(im, (x, y))
        if s is None:
            label, col = "CUT · pop-up over the slides", (220, 38, 38)
        elif s.decision == "keep":
            label, col = f"{s.idx + 1}. keep", (22, 163, 74)
        else:
            label, col = f"{s.idx + 1}. {s.decision.upper()}", (220, 38, 38) if s.decision == "cut" else (202, 138, 4)
        if s is None or s.decision != "keep":
            d.rectangle([x, y, x + tw, y + th], outline=col, width=5)
        d.text((x, y + th + 6), label, font=_font(14, True), fill=col)
    out.save(png)
    return png


def write_reports(results: list[PublishResult], videos: dict, out_dir: str | Path, rules: dict, render_video: bool = True) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths: dict = {}
    lines = ["# Webinar publish check", "",
             "Slides and pop-ups are found from pixels. The model reads each slide's title and markings once and each "
             "pop-up once. Cuts and chapters are decided by the rules in `rules/publish_rules.json`. The published "
             "version is cropped to the shared screen, so the attendee chat (names) is not in it.", ""]
    edl = {}
    for r in results:
        paths[f"{r.recording}_sheet"] = contact_sheet(r, out / f"{r.recording}_slides.png")
        if render_video:
            paths[f"{r.recording}_published"] = write_published(r, videos[r.recording], out / f"{r.recording}_published.mp4", rules)
        kept = r.duration - sum(c.end - c.start for c in r.cuts)
        lines += [f"## {r.recording}: {r.verdict}", "",
                  f"{len(r.slides)} slides · {len(r.scan.overlays)} pop-up(s) · {ts(r.duration)} recorded, {ts(kept)} after cuts", ""]
        if r.cuts:
            lines += ["| Cut | Why | Status |", "|---|---|---|"] + \
                     [f"| {ts(c.start)}-{ts(c.end)} | {c.reason} | {c.status} |" for c in r.cuts] + [""]
        lines += ["Chapters for the video description (published timeline):", "", "```"] + \
                 [f"{ts(t)} {title}" for t, title in r.chapters] + ["```", ""]
        lines += [f"- {n}" for n in r.notes] + ["", f"![{r.recording} slides]({r.recording}_slides.png)", ""]
        edl[r.recording] = {"verdict": r.verdict, "cuts": [c.__dict__ for c in r.cuts],
                            "chapters": [{"t": t, "title": c} for t, c in r.chapters], "crop": rules["screen"]}
    (out / "edit_list.json").write_text(json.dumps(edl, indent=2))
    (out / "report.md").write_text("\n".join(lines))
    paths["report"] = out / "report.md"
    return paths
