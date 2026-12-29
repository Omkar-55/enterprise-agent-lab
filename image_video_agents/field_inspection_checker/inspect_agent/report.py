"""Outputs a field-ops team uses: a review CSV, messages back to technicians, and an audit list."""
from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .check import ACCEPT, AUDIT, RETURN, JobResult

COLORS = {ACCEPT: (21, 128, 61), RETURN: (180, 83, 9), AUDIT: (185, 28, 28)}


def _font(size, bold=True):
    p = f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def checklist_sheet(results: list[JobResult], photo_dir: Path, out: Path, shots: list[str]) -> Path:
    tw, th = 220, 165
    sheet = Image.new("RGB", (260 + len(shots) * (tw + 10), 50 + len(results) * (th + 20)), "white")
    d = ImageDraw.Draw(sheet)
    for k, s in enumerate(shots):
        d.text((260 + k * (tw + 10), 15), s.replace("_", " "), font=_font(16), fill=(75, 85, 99))
    for i, r in enumerate(results):
        y = 50 + i * (th + 20)
        d.text((10, y + 20), r.job.job_id, font=_font(20), fill=(31, 41, 55))
        bw = d.textlength(r.verdict, font=_font(14, False)) + 16
        d.rounded_rectangle((10, y + 55, 10 + bw, y + 80), 10, fill=COLORS[r.verdict])
        d.text((18, y + 59), r.verdict, font=_font(14, False), fill="white")
        for k, s in enumerate(shots):
            x = 260 + k * (tw + 10)
            name = r.checklist.get(s, "")
            if name:
                img = Image.open(photo_dir / name).convert("RGB")
                img.thumbnail((tw, th))
                sheet.paste(img, (x, y))
            else:
                d.rectangle((x, y, x + tw, y + th), outline=(185, 28, 28), width=4)
                d.text((x + 60, y + th // 2 - 10), "MISSING", font=_font(20), fill=(185, 28, 28))
    sheet.save(out, optimize=True)
    return out


def write_reports(results: list[JobResult], photo_dir: str | Path, out_dir: str | Path, shots: list[str]) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    review = out / "job_review.csv"
    with review.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["job_id", "site_id", "technician", "verdict", "findings", "message_to_technician", "model_cost_usd"])
        for r in results:
            w.writerow([r.job.job_id, r.job.site_id, r.job.technician, r.verdict,
                        " | ".join(f"{x.code}: {x.message}" for x in r.findings), r.tech_message, f"{r.cost_usd:.5f}"])
    md = out / "summary.md"
    lines = ["# Field job photo review", "", f"![Checklist]({'checklist.png'})", ""]
    for v, title in ((AUDIT, "Send to audit"), (RETURN, "Return to technician"), (ACCEPT, "Accepted")):
        rs = [r for r in results if r.verdict == v]
        if rs:
            lines += [f"## {title} ({len(rs)})", ""]
            for r in rs:
                lines.append(f"- **{r.job.job_id}** at {r.job.site_id} ({r.job.technician})")
                lines += [f"  - {x.message}" for x in r.findings if x.level != "info"]
            lines.append("")
    md.write_text("\n".join(lines))
    sheet = checklist_sheet(results, Path(photo_dir), out / "checklist.png", shots)
    return {"review": review, "summary": md, "sheet": sheet}
