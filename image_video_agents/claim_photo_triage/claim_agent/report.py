"""Outputs a claims team uses: a routed queue, adjuster notes, and a contact sheet of the photos."""
from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .triage import FAST, REVIEW, SIU, ClaimResult

COLORS = {FAST: (21, 128, 61), REVIEW: (180, 83, 9), SIU: (185, 28, 28)}


def _font(size, bold=True):
    p = f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def contact_sheet(results: list[ClaimResult], photo_dir: Path, out: Path) -> Path:
    tw, th, cols = 420, 240, 3
    rows = (len(results) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (tw + 20) + 20, rows * (th + 110) + 20), "white")
    d = ImageDraw.Draw(sheet)
    for i, r in enumerate(results):
        x, y = 20 + (i % cols) * (tw + 20), 20 + (i // cols) * (th + 110)
        img = Image.open(photo_dir / r.claim.photos[0]).convert("RGB")
        img.thumbnail((tw, th))
        sheet.paste(img, (x, y + 36))
        d.text((x, y + 6), r.claim.claim_id, font=_font(20), fill=(31, 41, 55))
        bw = d.textlength(r.route, font=_font(15, False)) + 20
        d.rounded_rectangle((x + 130, y + 4, x + 130 + bw, y + 30), 12, fill=COLORS[r.route])
        d.text((x + 140, y + 8), r.route, font=_font(15, False), fill="white")
        first = r.reasons[0] if r.reasons else ""
        first = first if len(first) <= 52 else first[:50] + "…"
        d.text((x, y + 40 + img.height + 6), first, font=_font(14, False), fill=(75, 85, 99))
    sheet.save(out, optimize=True)
    return out


def write_reports(results: list[ClaimResult], photo_dir: str | Path, out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    queue = out / "triage_queue.csv"
    with queue.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["claim_id", "policy_id", "route", "claimed_amount", "tariff_estimate", "parts_seen", "reasons",
                    "model_cost_usd"])
        for r in results:
            w.writerow([r.claim.claim_id, r.claim.policy_id, r.route, r.claim.claimed_amount, r.estimate,
                        "; ".join(f"{p}:{s}" for p, s in r.seen_parts.items()), " | ".join(r.reasons),
                        f"{r.cost_usd:.5f}"])
    notes = out / "adjuster_notes.md"
    counts = {k: sum(r.route == k for r in results) for k in (FAST, REVIEW, SIU)}
    body = [f"# Claim photo triage · {len(results)} claims", "",
            f"**{counts[FAST]} fast-track · {counts[REVIEW]} adjuster review · {counts[SIU]} SIU referral**", "",
            "![Contact sheet](contact_sheet.png)", ""]
    for r in sorted(results, key=lambda r: [SIU, REVIEW, FAST].index(r.route)):
        body += ["```", r.adjuster_note, "```", ""]
    notes.write_text("\n".join(body))
    sheet = contact_sheet(results, Path(photo_dir), out / "contact_sheet.png")
    return {"queue": queue, "notes": notes, "sheet": sheet}
