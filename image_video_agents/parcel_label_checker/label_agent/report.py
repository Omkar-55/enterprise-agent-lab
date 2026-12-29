"""Outputs a dispatch dock uses: a pickup-gate CSV, a supervisor checklist and a contact sheet."""
from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .dispatch import DISPATCH, HOLD, RELABEL, ParcelResult

COLORS = {DISPATCH: (21, 128, 61), RELABEL: (180, 83, 9), HOLD: (185, 28, 28)}


def _font(size, bold=True):
    p = f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def _fit(d, text, font, width):
    if d.textlength(text, font=font) <= width:
        return text
    while text and d.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text + "…"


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


def contact_sheet(results: list[ParcelResult], photo_dir: Path, out: Path) -> Path:
    tw, th, cols = 300, 345, 4
    rows = (len(results) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (tw + 20) + 20, rows * (th + 125) + 20), "white")
    d = ImageDraw.Draw(sheet)
    for i, r in enumerate(results):
        x, y = 20 + (i % cols) * (tw + 20), 20 + (i // cols) * (th + 125)
        img = Image.open(photo_dir / r.parcel.photo).convert("RGB")
        img.thumbnail((tw, th))
        sheet.paste(img, (x, y + 40))
        d.text((x, y + 8), r.parcel.parcel_id, font=_font(20), fill=(31, 41, 55))
        bw = d.textlength(r.route, font=_font(14, False)) + 20
        d.rounded_rectangle((x + tw - bw, y + 6, x + tw, y + 32), 12, fill=COLORS[r.route])
        d.text((x + tw - bw + 10, y + 10), r.route, font=_font(14, False), fill="white")
        ty = y + 46 + img.height
        title = r.findings[0].short if r.findings else f"OK · {r.parcel.city} {r.parcel.pincode}"
        d.text((x, ty), _fit(d, title, _font(15), tw), font=_font(15), fill=(31, 41, 55))
        for k, line in enumerate(_wrap(d, r.headline if r.findings else "Cleared for pickup", _font(13, False), tw)[:2]):
            d.text((x, ty + 24 + 18 * k), line, font=_font(13, False), fill=(75, 85, 99))
    sheet.save(out, optimize=True)
    return out


def write_reports(results: list[ParcelResult], photo_dir: str | Path, out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    gate = out / "pickup_gate.csv"
    with gate.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["parcel_id", "order_id", "awb", "route", "action", "findings", "label_tracking", "label_pincode",
                    "label_weight_kg", "scale_kg", "model_cost_usd"])
        for r in results:
            w.writerow([r.parcel.parcel_id, r.parcel.order_id, r.parcel.awb, r.route, r.headline,
                        " | ".join(f"{f.code}: {f.message}" for f in r.findings), r.reading.tracking_number,
                        r.reading.ship_to_pincode, r.reading.weight_kg, r.parcel.scale_kg, f"{r.cost_usd:.5f}"])
    counts = {k: sum(r.route == k for r in results) for k in (DISPATCH, RELABEL, HOLD)}
    body = [f"# Dispatch label check · {len(results)} parcels", "",
            f"**{counts[DISPATCH]} cleared · {counts[RELABEL]} relabel at the dock · {counts[HOLD]} hold**", "",
            "![Contact sheet](contact_sheet.png)", "", "## Before pickup", ""]
    for r in sorted(results, key=lambda r: [HOLD, RELABEL, DISPATCH].index(r.route)):
        if r.route == DISPATCH:
            continue
        body.append(f"- [ ] **{r.parcel.parcel_id}** ({r.route}): {r.headline}")
        body += [f"  - {f.message}" for f in r.findings]
    body += ["", "## Cleared", "", ", ".join(r.parcel.parcel_id for r in results if r.route == DISPATCH) or "none"]
    notes = out / "dock_checklist.md"
    notes.write_text("\n".join(body) + "\n")
    sheet = contact_sheet(results, Path(photo_dir), out / "contact_sheet.png")
    return {"gate": gate, "notes": notes, "sheet": sheet}
