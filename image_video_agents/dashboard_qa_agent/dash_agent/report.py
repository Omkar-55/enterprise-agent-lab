"""Outputs a BI team uses before the weekly send: a QA CSV, a release note and a contact sheet."""
from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .qa import BLOCK, FIX, SEND, QaResult

COLORS = {SEND: (21, 128, 61), FIX: (180, 83, 9), BLOCK: (185, 28, 28)}
SHORT = {"STALE_PERIOD": "Last week's data", "KPI_MISMATCH": "KPI off the source", "CATEGORY_MISSING": "Region missing",
         "BAR_HEIGHT_MISMATCH": "Bar drawn at wrong height", "AXIS_TRUNCATED": "Axis doesn't start at 0",
         "BAR_LABEL_MISMATCH": "Bar labels off the source", "TILE_CHART_DISAGREE": "Tiles and chart disagree",
         "BAR_COUNT_MISMATCH": "Bar count differs", "KPI_MISSING": "KPI tile missing", "CHART_MISSING": "Chart missing",
         "CATEGORY_UNKNOWN": "Unknown category", "UNREADABLE": "Screenshot unreadable", "UNIT_INCONSISTENT": "Units differ"}


def _font(size, bold=True):
    p = f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def _wrap(d, text, font, width):
    lines, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}".strip()
        if d.textlength(t, font=font) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + [cur]


def contact_sheet(results: list[QaResult], screens: Path, out: Path) -> Path:
    tw, th, cols = 420, 250, 3
    rows = (len(results) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (tw + 24) + 24, rows * (th + 130) + 24), "white")
    d = ImageDraw.Draw(sheet)
    for i, r in enumerate(results):
        x, y = 24 + (i % cols) * (tw + 24), 24 + (i // cols) * (th + 130)
        img = Image.open(screens / r.dash.image).convert("RGB")
        img.thumbnail((tw, th))
        sheet.paste(img, (x, y + 40))
        d.rectangle((x, y + 40, x + img.width - 1, y + 40 + img.height - 1), outline=(226, 232, 240))
        d.text((x, y + 8), r.dash.dashboard_id, font=_font(20), fill=(31, 41, 55))
        bw = d.textlength(r.route, font=_font(14, False)) + 20
        d.rounded_rectangle((x + tw - bw, y + 6, x + tw, y + 32), 12, fill=COLORS[r.route])
        d.text((x + tw - bw + 10, y + 10), r.route, font=_font(14, False), fill="white")
        ty = y + 48 + img.height
        title = SHORT.get(r.findings[0].code, r.findings[0].code) if r.findings else "Matches the source data"
        if len(r.findings) > 1:
            title += f" (+{len(r.findings) - 1} more)"
        d.text((x, ty), title, font=_font(15), fill=(31, 41, 55))
        detail = r.findings[0].message if r.findings else "Cleared to send"
        for k, line in enumerate(_wrap(d, detail, _font(13, False), tw)[:3]):
            d.text((x, ty + 24 + 18 * k), line, font=_font(13, False), fill=(75, 85, 99))
    sheet.save(out, optimize=True)
    return out


def write_reports(results: list[QaResult], screens: str | Path, out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    qa = out / "dashboard_qa.csv"
    with qa.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["dashboard_id", "route", "findings", "period_shown", "model_cost_usd"])
        for r in results:
            w.writerow([r.dash.dashboard_id, r.route, " | ".join(f"{x.code}: {x.message}" for x in r.findings),
                        r.reading.period_text, f"{r.cost_usd:.5f}"])
    counts = {k: sum(r.route == k for r in results) for k in (SEND, FIX, BLOCK)}
    body = [f"# Dashboard QA · {len(results)} screenshots", "",
            f"**{counts[SEND]} send · {counts[FIX]} fix first · {counts[BLOCK]} blocked**", "",
            "![Contact sheet](contact_sheet.png)", ""]
    for r in sorted(results, key=lambda r: [BLOCK, FIX, SEND].index(r.route)):
        body.append(f"## {r.dash.dashboard_id} · {r.route}")
        body += [f"- **{SHORT.get(x.code, x.code)}:** {x.message}" for x in r.findings] or ["- Matches the source data"]
        body.append("")
    notes = out / "release_note.md"
    notes.write_text("\n".join(body))
    sheet = contact_sheet(results, Path(screens), out / "contact_sheet.png")
    return {"qa": qa, "notes": notes, "sheet": sheet}
