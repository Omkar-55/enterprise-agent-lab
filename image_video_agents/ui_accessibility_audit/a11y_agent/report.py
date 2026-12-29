"""Annotated screenshot (numbered boxes) and a developer-ready issue list with WCAG references and fixes."""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .audit import AuditResult
from .pixels import box_px
from .schemas import ScreenReading


def _font(size):
    p = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def annotate(res: AuditResult, reading: ScreenReading, out_png: Path) -> Path:
    img = Image.open(res.screenshot).convert("RGB")
    d = ImageDraw.Draw(img)
    worst = {}
    for i in res.issues:
        worst[i.element_id] = "fail" if i.severity == "fail" or worst.get(i.element_id) == "fail" else "warn"
    for e in reading.elements:
        if e.id not in worst:
            continue
        col = (220, 30, 30) if worst[e.id] == "fail" else (230, 140, 0)
        x0, y0, x1, y1 = box_px(e.box, img.size)
        d.rectangle((x0 - 4, y0 - 4, x1 + 4, y1 + 4), outline=col, width=5)
        tag = str(e.id)
        cx = min(x1 + 13, img.width - 23)  # keep the badge inside the image
        cy = max(y0 - 5, 23)
        d.ellipse((cx - 21, cy - 21, cx + 21, cy + 21), fill=col)
        d.text((cx - d.textlength(tag, font=_font(24)) / 2, cy - 14), tag, font=_font(24), fill="white")
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png)
    return out_png


def write_report(res: AuditResult, reading: ScreenReading, run_info: dict, out_dir: Path) -> dict[str, Path]:
    stem = res.screenshot.stem
    png = annotate(res, reading, out_dir / f"{stem}_annotated.png")
    fails = [i for i in res.issues if i.severity == "fail"]
    warns = [i for i in res.issues if i.severity == "warn"]
    md = [f"# Accessibility audit · {res.screenshot.name}", "",
          f"**{len(fails)} WCAG failures · {len(warns)} warnings** · {res.elements_checked} elements · "
          f"scale {res.scale:g}x", "", f"<img src=\"{png.name}\" width=\"390\">", ""]
    if res.issues:
        md += ["| # | Severity | WCAG 2.2 | Issue | Fix |", "|---|---|---|---|---|"]
        md += [f"| {i.element_id} | {i.severity} | {i.wcag} | {i.message} | {i.fix} |" for i in res.issues]
    else:
        md.append("No issues found by these checks. Screen-reader order, focus and dynamic behaviour still need a manual test.")
    md += ["", f"<sub>model `{run_info['model']}` · est. cost "
           + (f"${run_info['cost_usd']:.4f}" if run_info.get("cost_usd") is not None else "n/a") + "</sub>"]
    md_path = out_dir / f"{stem}.md"
    md_path.write_text("\n".join(md) + "\n")
    js = out_dir / f"{stem}.json"
    js.write_text(json.dumps({"issues": [{**i.__dict__, "wcag": i.wcag} for i in res.issues],
                              "measured": res.measured, **run_info}, indent=2))
    return {"markdown": md_path, "json": js, "annotated": png}
