"""Compliance report: verdict, timestamped issues, and a contact sheet with failing text boxed."""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .rules import Report
from .video import grab_frame


def _font(size):
    p = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def contact_sheet(video: Path, report: Report, out_png: Path, thumb_h: int = 420) -> Path:
    """One thumbnail per timestamped issue, failing text boxed in red."""
    shots = [i for i in report.issues if i.at_s is not None][:6]
    tmp = Path(tempfile.mkdtemp())
    try:
        thumbs = []
        for k, iss in enumerate(shots):
            png = grab_frame(video, iss.at_s + 0.05, tmp / f"f{k}.png")
            img = Image.open(png).convert("RGB")
            d = ImageDraw.Draw(img)
            if iss.box:
                y0, x0, y1, x1 = iss.box
                W, H = img.size
                d.rectangle((x0 / 1000 * W - 6, y0 / 1000 * H - 6, x1 / 1000 * W + 6, y1 / 1000 * H + 6),
                            outline=(240, 40, 40), width=6)
            scale = thumb_h / img.height
            img = img.resize((int(img.width * scale), thumb_h))
            label = Image.new("RGB", (img.width, 60), "white")
            ld = ImageDraw.Draw(label)
            ld.text((8, 6), f"{iss.at_s:.1f}s", font=_font(15), fill=(75, 85, 99))
            ld.text((8, 30), iss.rule.replace("_", " ").lower(), font=_font(15), fill=(185, 28, 28))
            tile = Image.new("RGB", (img.width, thumb_h + 60), "white")
            tile.paste(label, (0, 0))
            tile.paste(img, (0, 60))
            thumbs.append(tile)
        if not thumbs:
            return out_png
        sheet = Image.new("RGB", (sum(t.width for t in thumbs) + 10 * (len(thumbs) + 1), thumb_h + 80), "white")
        x = 10
        for t in thumbs:
            sheet.paste(t, (x, 10))
            x += t.width + 10
        out_png.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(out_png, optimize=True)
        return out_png
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def write_report(video: Path, report: Report, run_info: dict, out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(report.video).stem
    sheet = contact_sheet(video, report, out_dir / f"{stem}_issues.png")
    md = [f"# Ad compliance · {report.video}", "",
          f"**Verdict: {report.verdict}** · channel `{report.channel}` · {report.duration_s:.1f}s · "
          f"{report.frames_checked} key frames checked · disclaimer on screen {report.disclaimer_seconds}s", ""]
    if sheet.exists():
        md += [f"![Issues]({sheet.name})", ""]
    if report.issues:
        md += ["| Severity | Rule | At | Detail |", "|---|---|---|---|"]
        md += [f"| {i.severity} | {i.rule} | {'' if i.at_s is None else f'{i.at_s:.1f}s'} | {i.message} |" for i in report.issues]
    else:
        md += ["No issues found against the rules in this run."]
    c = run_info.get("cost_usd")
    md += ["", f"<sub>model `{run_info['model']}` · tokens {run_info['input_tokens']:,} in / {run_info['output_tokens']:,} out"
           + (f" · est. ${c:.4f}" if c is not None else "") + "</sub>"]
    md_path = out_dir / f"{stem}.md"
    md_path.write_text("\n".join(md) + "\n")
    js = out_dir / f"{stem}.json"
    js.write_text(json.dumps({"verdict": report.verdict, "issues": [i.__dict__ for i in report.issues], **run_info},
                             indent=2))
    return {"markdown": md_path, "json": js, "sheet": sheet}
