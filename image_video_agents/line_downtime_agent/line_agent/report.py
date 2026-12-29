"""Shift report: timeline chart, stop contact sheets, Markdown summary, CSV and maintenance ticket drafts."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .analysis import LineResult

LABEL = {"jam": "Jam", "starved": "Starved (no infeed)", "breakdown": "Breakdown", "planned_stop": "Planned stop",
         "short_stop": "Short stop, no reason shown", "unknown": "Unknown"}
COLOUR = {"jam": (234, 88, 12), "starved": (234, 179, 8), "breakdown": (220, 38, 38), "planned_stop": (100, 116, 139),
          "short_stop": (168, 85, 247), "unknown": (75, 85, 99)}
RUN, SLOW, INK, MUTED = (34, 197, 94), (134, 239, 172), (17, 24, 39), (107, 114, 128)


def _font(size, bold=False):
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/System/Library/Fonts/Supplemental/Arial.ttf", "C:/Windows/Fonts/arial.ttf"]:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def timeline(results: list[LineResult], png: Path) -> Path:
    f, fb = _font(15), _font(16, True)
    left, width, row = 170, 900, 70
    longest = max(r.duration_s for r in results)
    img = Image.new("RGB", (left + width + 30, 70 + row * len(results) + 80), "white")
    d = ImageDraw.Draw(img)
    d.text((20, 16), "Line 3 shift timeline: running, slow and stopped", font=fb, fill=INK)
    x = lambda t: left + t / longest * width
    for i, r in enumerate(results):
        y = 60 + i * row
        d.text((20, y + 10), r.clip, font=f, fill=INK)
        d.text((20, y + 30), f"OEE (A×P) {r.oee['oee_ap']:.0%}", font=f, fill=MUTED)
        d.rectangle([x(0), y + 8, x(r.duration_s), y + 40], fill=RUN)
        for a, b, _ in r.slow:
            d.rectangle([x(a), y + 8, x(b), y + 40], fill=SLOW)
        for s in r.stops:
            d.rectangle([x(s.start), y + 8, x(s.end), y + 40], fill=COLOUR[s.cause])
            d.text((x(s.start) + 4, y + 16), f"{s.cause.replace('_', ' ')} {s.seconds:.0f}s", font=_font(13, True), fill="white")
        for t in r.unit_times:
            d.line([x(t), y + 42, x(t), y + 50], fill=INK, width=2)
    yb = 60 + row * len(results)
    for t in range(0, int(longest) + 1, 10):
        d.text((x(t) - 8, yb), f"{t}s", font=_font(12), fill=MUTED)
    lx = left
    for name, col in [("running", RUN), ("slow", SLOW)] + [(LABEL[k].split(" (")[0].split(",")[0], COLOUR[k]) for k in COLOUR]:
        d.rectangle([lx, yb + 30, lx + 14, yb + 44], fill=col)
        d.text((lx + 20, yb + 29), name, font=_font(13), fill=INK)
        lx += 30 + int(d.textlength(name, font=_font(13)))
    d.text((left, yb + 52), "Ticks under each bar are cartons counted at the photo-eye.", font=_font(12), fill=MUTED)
    img.save(png)
    return png


def contact_sheet(r: LineResult, png: Path) -> Path | None:
    if not r.frames_for_review:
        return None
    tw, th = 480, 270
    f = _font(15, True)
    sheet = Image.new("RGB", (tw * 2 + 30, (th + 50) * len(r.frames_for_review) + 10), "white")
    d = ImageDraw.Draw(sheet)
    for i, (k, pngs) in enumerate(sorted(r.frames_for_review.items())):
        s = r.stops[k - 1]
        y = 10 + i * (th + 50)
        d.text((10, y), f"Stop {k}: {LABEL[s.cause]} · {s.start:.0f}-{s.end:.0f}s · {s.status}", font=f, fill=COLOUR[s.cause])
        for j, p in enumerate(pngs):
            sheet.paste(Image.open(p).convert("RGB").resize((tw, th)), (10 + j * (tw + 10), y + 26))
    sheet.save(png)
    return png


def write_reports(results: list[LineResult], out_dir: str | Path, rules: dict) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {"timeline": timeline(results, out / "timeline.png")}
    for r in results:
        cs = contact_sheet(r, out / f"{r.clip}_stops.png")
        if cs:
            paths[f"{r.clip}_stops"] = cs
    with open(out / "stops.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["clip", "start_s", "end_s", "seconds", "cause", "planned", "status", "model_cause", "hmi_text",
                    "fault_code", "evidence", "notes"])
        for r in results:
            for s in r.stops:
                w.writerow([r.clip, s.start, s.end, s.seconds, s.cause, s.planned, s.status, s.model_cause or "",
                            s.hmi_text, s.fault_code, json.dumps(s.evidence), " | ".join(s.notes)])
    tickets = []
    for r in results:
        for s in r.stops:
            if s.cause == "breakdown":
                fc = rules["fault_codes"].get(s.fault_code, {})
                tickets.append({"status": "draft, not sent", "line": rules["line"], "camera": r.clip,
                                "stopped_at_s": s.start, "downtime_s": s.seconds, "fault_code": s.fault_code or "unknown",
                                "fault": fc.get("text", "not read"), "route_to": fc.get("owner", "Line lead"),
                                "evidence": f"Belt stopped, {s.evidence.get('lamp')} lamp; HMI: {s.hmi_text or 'not read'}"})
    (out / "maintenance_tickets.json").write_text(json.dumps(tickets, indent=2))
    lines = [f"# Downtime report: {rules['line']}", "",
             "Counts and stop times come from pixels (photo-eye crossing, belt motion, stack light). The model reads "
             "the HMI and fault code from two frames per stop; where it disagrees with the pixels, the stop is marked "
             "for review. Quality (rejects) is not measured, so OEE here is availability × performance.", "",
             "| Camera | Units | Availability | Performance | OEE (A×P) | Unplanned downtime | Planned stops |",
             "|---|---|---|---|---|---|---|"]
    for r in results:
        o = r.oee
        lines.append(f"| {r.clip} | {o['units']} | {o['availability']:.0%} | {o['performance']:.0%} | {o['oee_ap']:.0%} | "
                     f"{o['downtime_s']:.0f}s | {o['planned_stop_s']:.0f}s |")
    for r in results:
        lines += [f"\n> ⚠️ {r.clip}: {w}" for w in r.warnings]
    lines += ["", "![Shift timeline](timeline.png)", "", "## Stops", "",
              "| Camera | When | Length | Cause (pixels) | Model says | Status | Notes |", "|---|---|---|---|---|---|---|"]
    for r in results:
        for s in r.stops:
            lines.append(f"| {r.clip} | {s.start:.0f}-{s.end:.0f}s | {s.seconds:.0f}s | {LABEL[s.cause]} | "
                         f"{LABEL.get(s.model_cause or '', '-')} | {s.status} | {'; '.join(s.notes) or '-'} |")
    slow = [(r.clip, a, b, k) for r in results for a, b, k in r.slow]
    if slow:
        lines += ["", "## Slow running", ""] + [f"- {c}: {a:.0f}-{b:.0f}s at {k:.0%} of rated belt speed" for c, a, b, k in slow]
    if tickets:
        lines += ["", "## Maintenance ticket drafts (not sent)", ""] + \
                 [f"- {t['camera']} at {t['stopped_at_s']:.0f}s: {t['fault_code']} {t['fault']}, {t['downtime_s']:.0f}s down → {t['route_to']}" for t in tickets]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    paths["report"] = out / "report.md"
    return paths
