"""Outputs a packaging team uses: a marked-up proof per artwork, a findings CSV and a proof report."""
from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .proof import APPROVE, ProofResult

KIND_RGB = {"legal": (185, 28, 28), "unrequested": (124, 58, 237), "copy": (180, 83, 9)}
OK_RGB = (21, 128, 61)


def _font(size, bold=True):
    p = f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def _px(box, w, h):
    return int(box[1] / 1000 * w), int(box[0] / 1000 * h), int(box[3] / 1000 * w), int(box[2] / 1000 * h)


def markup(res: ProofResult, artwork: Path, approved_fields: set[str], out: Path) -> Path:
    img = Image.open(artwork).convert("RGB")
    w, h = img.size
    d = ImageDraw.Draw(img)
    for box, where in res.changed:  # approved changes, dashed green
        if where in approved_fields:
            x0, y0, x1, y1 = _px(box, w, h)
            for k in range(x0, x1, 16):
                d.line((k, y0 - 4, min(k + 8, x1), y0 - 4), fill=OK_RGB, width=3)
                d.line((k, y1 + 4, min(k + 8, x1), y1 + 4), fill=OK_RGB, width=3)
    n = 0
    for f in res.findings:
        boxes = [f.box] if f.box else (res.unnamed_changes if f.code == "UNREQUESTED_CHANGE" else [])
        if not boxes:
            continue
        n += 1
        for box in boxes:
            x0, y0, x1, y1 = _px(box, w, h)
            d.rectangle((x0 - 6, y0 - 6, x1 + 6, y1 + 6), outline=KIND_RGB[f.kind], width=4)
        x0, y0 = _px(boxes[0], w, h)[:2]
        d.ellipse((x0 - 22, y0 - 22, x0 + 8, y0 + 8), fill=KIND_RGB[f.kind])
        d.text((x0 - 7, y0 - 7), str(n), font=_font(18), fill="white", anchor="mm")
    banner = "APPROVE" if res.decision == APPROVE else f"RETURN TO DESIGN · {len(res.findings)} finding(s)"
    canvas = Image.new("RGB", (w, h + 50), "white")
    canvas.paste(img, (0, 50))
    cd = ImageDraw.Draw(canvas)
    cd.rectangle((0, 0, w, 50), fill=OK_RGB if res.decision == APPROVE else (185, 28, 28))
    cd.text((16, 12), f"{res.name} · {banner}", font=_font(22), fill="white")
    canvas.save(out, optimize=True)
    return out


def write_reports(results: list[ProofResult], art_dir: Path, deck: dict, out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    approved = set(deck["change_request"]["approved_changes"])
    marks = {r.name: markup(r, art_dir / f"{r.name}.png", approved, out / f"{r.name}_markup.png") for r in results}
    fcsv = out / "proof_findings.csv"
    with fcsv.open("w", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["artwork", "decision", "kind", "code", "message"])
        for r in results:
            for x in r.findings or []:
                wr.writerow([r.name, r.decision, x.kind, x.code, x.message])
            if not r.findings:
                wr.writerow([r.name, r.decision, "", "", "matches the copy deck; only approved areas changed"])
    cr = deck["change_request"]
    body = [f"# Artwork proof · {deck['sku']} · change request {cr['id']}", "", f"Change requested: {cr['summary']}.", "",
            "Purple boxes are changes nobody asked for; red are legal issues; dashed green are the approved changes.",
            ""]
    for r in results:
        body.append(f"## {r.name} · {r.decision.replace('_', ' ').lower()}")
        body.append("")
        body.append(f"![{r.name} marked up]({marks[r.name].name})")
        body.append("")
        body += [f"{i}. **{x.kind}** · {x.message}" for i, x in enumerate(r.findings, 1)] or \
            ["Matches the copy deck and only the approved areas changed."]
        body.append("")
    rep = out / "proof_report.md"
    rep.write_text("\n".join(body))
    # contact sheet of the markups
    thumbs = [Image.open(marks[r.name]) for r in results]
    tw = 560
    th = int(thumbs[0].height * tw / thumbs[0].width)
    sheet = Image.new("RGB", (2 * (tw + 16) + 16, ((len(thumbs) + 1) // 2) * (th + 16) + 16), "white")
    for i, t in enumerate(thumbs):
        sheet.paste(t.resize((tw, th)), (16 + (i % 2) * (tw + 16), 16 + (i // 2) * (th + 16)))
    sheet.save(out / "contact_sheet.png", optimize=True)
    return {"csv": fcsv, "report": rep, "sheet": out / "contact_sheet.png", **{f"markup_{k}": v for k, v in marks.items()}}
