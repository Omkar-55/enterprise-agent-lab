"""Stitched map with findings, a findings sheet, report.md and work-order drafts."""
from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .inspect import FlightResult, colourise

LABEL = {"hot_cell": "Hot cell", "bypass_diode": "Bypass diode", "panel_offline": "Panel offline",
         "string_offline": "String offline"}
SEV_COL = {"urgent": (239, 68, 68), "high": (250, 204, 21), "medium": (56, 189, 248)}


def _font(size, bold=False):
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/System/Library/Fonts/Supplemental/Arial.ttf", "C:/Windows/Fonts/arial.ttf"]:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def map_png(r: FlightResult, rules: dict, png: Path, wrap: int = 1400) -> Path:
    """The stitched flight with every panel ID and finding marked, wrapped into strips so it fits a page."""
    img = colourise(r.mosaic.temp, rules).convert("RGB")
    d = ImageDraw.Draw(img)
    f, fb = _font(11), _font(13, True)
    for p in r.panels:
        d.text((p.box[0] + 3, p.box[1] + 3), p.pid, font=f, fill=(230, 230, 240))
    for a in r.anomalies:
        col = SEV_COL[a.severity]
        d.rectangle(a.box, outline=col, width=3)
        d.text((a.box[0] + 3, a.box[3] - 18), f"{LABEL[a.kind]} +{a.delta_c:.0f}°C", font=fb, fill=col)
    strips = [img.crop((x, 0, min(img.width, x + wrap), img.height)) for x in range(0, img.width, wrap)]
    head = 34
    out = Image.new("RGB", (wrap, head + sum(s.height + 8 for s in strips)), (12, 12, 18))
    dd = ImageDraw.Draw(out)
    status = "VALID" if r.valid else "PROVISIONAL (low irradiance)"
    dd.text((10, 8), f"{r.flight} · {len(r.panels)} panels · {len(r.anomalies)} findings · {status}", font=_font(16, True),
            fill=(240, 240, 240) if r.valid else (250, 204, 21))
    y = head
    for s in strips:
        out.paste(s, (0, y))
        y += s.height + 8
    out.save(png)
    return png


def findings_sheet(r: FlightResult, png: Path) -> Path | None:
    if not r.anomalies:
        return None
    th = 260
    tiles = []
    for a in r.anomalies:
        im = Image.open(r.crops[a.pid]).convert("RGB")
        im = im.resize((int(im.width * th / im.height), th))
        tiles.append((a, im))
    width = sum(t.width + 12 for _, t in tiles) + 12
    out = Image.new("RGB", (width, th + 80), "white")
    d = ImageDraw.Draw(out)
    x = 12
    for a, t in tiles:
        out.paste(t, (x, 12))
        d.text((x, th + 18), f"{a.pid} · {LABEL[a.kind]} · +{a.delta_c:.0f}°C", font=_font(14, True), fill=SEV_COL[a.severity][:3] if a.severity != "high" else (161, 98, 7))
        d.text((x, th + 40), f"{a.severity} · {a.status}", font=_font(13), fill=(75, 85, 99))
        x += t.width + 12
    out.save(png)
    return png


def write_reports(results: list[FlightResult], out_dir: str | Path, rules: dict) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths: dict = {}
    for r in results:
        paths[f"{r.flight}_map"] = map_png(r, rules, out / f"{r.flight}_map.png")
        sheet = findings_sheet(r, out / f"{r.flight}_findings.png")
        if sheet:
            paths[f"{r.flight}_findings"] = sheet
    with open(out / "work_orders.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["status", "site", "flight", "panels", "finding", "delta_c", "severity", "action", "review"])
        for r in results:
            for a in r.anomalies:
                w.writerow(["draft, not sent", rules["site"], r.flight, " ".join(a.members or [a.pid]), LABEL[a.kind],
                            a.delta_c, a.severity, rules["actions"][a.kind],
                            "; ".join(a.notes) if a.notes else ("confirmed" if a.status == "confirmed" else "")])
    lines = [f"# Thermal inspection: {rules['site']}", "",
             "Panels, temperatures and patterns come from the stitched thermal map (each point is the median of every "
             "frame that saw it, so glare moving with the camera drops out). The model reads the HUD and gives a "
             "second opinion on each finding; disagreements are marked for review. Work orders are drafts.", "",
             "| Flight | Panels | Irradiance | Valid | Urgent | High | Medium |", "|---|---|---|---|---|---|---|"]
    for r in results:
        c = {s: sum(a.severity == s for a in r.anomalies) for s in ("urgent", "high", "medium")}
        lines.append(f"| {r.flight} | {len(r.panels)} | {r.hud.get('irradiance_w_m2') or '?'} W/m² | "
                     f"{'yes' if r.valid else 'no, provisional'} | {c['urgent']} | {c['high']} | {c['medium']} |")
    for r in results:
        lines += [f"\n> ⚠️ {r.flight}: {w}" for w in r.warnings]
    lines += ["", "## Findings", "", "| Flight | Panel(s) | Finding | ΔT | Severity | Model | Status | Action |",
              "|---|---|---|---|---|---|---|---|"]
    for r in results:
        for a in r.anomalies:
            lines.append(f"| {r.flight} | {', '.join(a.members or [a.pid])} | {LABEL[a.kind]} ({a.detail}) | +{a.delta_c:.1f}°C | "
                         f"{a.severity} | {(a.model_kind or '-').replace('_', ' ')} | {a.status} | {rules['actions'][a.kind]} |")
    for r in results:
        lines += ["", f"![{r.flight} map]({r.flight}_map.png)"]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    paths["report"] = out / "report.md"
    return paths
