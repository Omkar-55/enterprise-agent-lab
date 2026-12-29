"""Outputs a returns team uses: a decision queue CSV, inspector notes and a contact sheet."""
from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .grading import AUTO, DECISIONS, HOLD, ON_RECEIPT, REVIEW, ReturnResult

COLORS = {AUTO: (21, 128, 61), ON_RECEIPT: (37, 99, 235), REVIEW: (180, 83, 9), HOLD: (185, 28, 28)}


def _font(size, bold=True):
    p = f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def contact_sheet(results: list[ReturnResult], photo_dir: Path, out: Path) -> Path:
    tw, th, cols = 360, 300, 3
    rows = (len(results) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (tw + 24) + 24, rows * (th + 120) + 24), "white")
    d = ImageDraw.Draw(sheet)
    for i, r in enumerate(results):
        x, y = 24 + (i % cols) * (tw + 24), 24 + (i // cols) * (th + 120)
        img = Image.open(photo_dir / r.ret.photos[0]).convert("RGB")
        img.thumbnail((tw, th - 40))
        sheet.paste(img, (x, y + 40))
        d.text((x, y + 8), r.ret.return_id, font=_font(20), fill=(31, 41, 55))
        label = r.decision.replace("_", " ")
        bw = d.textlength(label, font=_font(14, False)) + 20
        d.rounded_rectangle((x + tw - bw, y + 6, x + tw, y + 32), 12, fill=COLORS[r.decision])
        d.text((x + tw - bw + 10, y + 10), label, font=_font(14, False), fill="white")
        ty = y + 46 + img.height
        if r.decision == HOLD:
            sub = "Not graded · refund on hold"
        else:
            sub = f"Grade {r.grade} · " + ("proposed " if r.decision == REVIEW else "") + f"refund INR {r.refund_inr:,.0f}"
        d.text((x, ty), sub, font=_font(15), fill=(31, 41, 55))
        d.text((x, ty + 24), r.headline, font=_font(13, False), fill=(75, 85, 99))
    sheet.save(out, optimize=True)
    return out


def write_reports(results: list[ReturnResult], photo_dir: str | Path, out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    queue = out / "returns_queue.csv"
    with queue.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["return_id", "order_id", "sku", "reason", "decision", "grade", "disposition", "price_inr",
                    "refund_inr", "recovery_inr", "seller_fault", "headline", "reasons", "model_cost_usd"])
        for r in results:
            w.writerow([r.ret.return_id, r.ret.order_id, r.ret.sku, r.ret.reason, r.decision, r.grade, r.disposition,
                        r.product.price_inr, r.refund_inr, r.recovery_inr, r.seller_fault, r.headline, " | ".join(r.reasons),
                        f"{r.cost_usd:.5f}"])
    counts = {k: sum(r.decision == k for r in results) for k in DECISIONS}
    paid = sum(r.refund_inr for r in results if r.decision == AUTO)
    recovered = sum(r.recovery_inr for r in results if r.decision != HOLD)
    body = [f"# Returns grading · {len(results)} returns", "",
            " · ".join(f"**{counts[k]}** {k.replace('_', ' ').lower()}" for k in DECISIONS), "",
            f"Auto-refunded INR {paid:,.0f} · expected resale recovery INR {recovered:,.0f}", "",
            "![Contact sheet](contact_sheet.png)", ""]
    for r in sorted(results, key=lambda r: [HOLD, REVIEW, ON_RECEIPT, AUTO].index(r.decision)):
        body += ["```", r.note, "```", ""]
    notes = out / "inspector_notes.md"
    notes.write_text("\n".join(body))
    sheet = contact_sheet(results, Path(photo_dir), out / "contact_sheet.png")
    return {"queue": queue, "notes": notes, "sheet": sheet}
