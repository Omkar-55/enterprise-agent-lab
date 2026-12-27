"""Outputs a field team uses: an annotated photo and task list per store, and one roll-up for the area manager."""
from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .audit import AuditResult


def _font(size: int):
    p = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def annotate(r: AuditResult, out_png: Path) -> Path:
    img = Image.open(r.photo).convert("RGB")
    d = ImageDraw.Draw(img)
    f = _font(max(14, img.width // 80))
    for g in r.pixels.gaps:
        d.rectangle((g.x0, g.y0, g.x1, g.y1), outline=(220, 30, 30), width=max(3, img.width // 400))
        label = ", ".join(f"{sku} -{n:g}" for sku, n in g.missing.items()) or "gap"
        tw = d.textlength(label, font=f)
        d.rectangle((g.x0, g.y0 - f.size - 8, g.x0 + tw + 10, g.y0), fill=(220, 30, 30))
        d.text((g.x0 + 5, g.y0 - f.size - 5), label, font=f, fill="white")
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, "JPEG", quality=85)
    return out_png


def store_markdown(r: AuditResult, annotated: Path, out_dir: Path) -> Path:
    s = r.scores
    pct = lambda v: "n/a" if v is None else f"{v:.0%}"  # noqa: E731
    lines = [f"# Shelf audit · {r.photo.stem}", "",
             f"**On-shelf availability:** {pct(s.get('osa'))} · **Planogram compliance:** "
             f"{pct(s.get('planogram_compliance'))} · **Price accuracy:** {pct(s.get('price_accuracy'))}", "",
             f"![Annotated shelf]({annotated.relative_to(out_dir).as_posix()})", "",
             "## Store tasks (in priority order)", ""]
    lines += [f"{i}. {t}" for i, t in enumerate(r.tasks, 1)] or ["No action needed: bay matches the planogram."]
    if r.findings:
        lines += ["", "## Findings", "", "| Type | SKU | Shelf | Detail | Evidence |", "|---|---|---|---|---|"]
        lines += [f"| {f.type} | {f.sku} | {f.shelf or ''} | {f.detail} | {f.evidence} |" for f in r.findings]
    if r.pixels.warnings:
        lines += ["", "**Photo checks:** " + "; ".join(r.pixels.warnings)]
    path = out_dir / f"{r.photo.stem}.md"
    path.write_text("\n".join(lines) + "\n")
    return path


def write_reports(results: list[AuditResult], out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rollup = out / "area_rollup.csv"
    tasks = out / "store_tasks.csv"
    with rollup.open("w", newline="") as fr, tasks.open("w", newline="") as ft:
        wr, wt = csv.writer(fr), csv.writer(ft)
        wr.writerow(["photo", "osa", "planogram_compliance", "price_accuracy", "out_of_stock", "price_mismatches",
                     "open_tasks", "model", "cost_usd"])
        wt.writerow(["photo", "priority", "task"])
        for r in results:
            md = store_markdown(r, annotate(r, out / "annotated" / f"{r.photo.stem}.jpg"), out)
            c = r.vision.cost_usd
            wr.writerow([r.photo.name, r.scores.get("osa"), r.scores.get("planogram_compliance"),
                         r.scores.get("price_accuracy"), sum(f.type == "OUT_OF_STOCK" for f in r.findings),
                         sum(f.type == "PRICE_MISMATCH" for f in r.findings), len(r.tasks), r.vision.model,
                         f"{c:.5f}" if c is not None else ""])
            for i, t in enumerate(r.tasks, 1):
                wt.writerow([r.photo.name, i, t])
    return {"rollup": rollup, "tasks": tasks}
