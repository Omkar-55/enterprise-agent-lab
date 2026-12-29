"""Outputs a site safety lead uses: an incident log, a shift report and snapshots with every person blurred."""
from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .safety import CLEAR, COACHING, INCIDENT, REVIEW, ClipResult, Incident

COLORS = {CLEAR: (21, 128, 61), COACHING: (180, 83, 9), INCIDENT: (185, 28, 28), REVIEW: (75, 85, 99)}
SEV = {"high": (185, 28, 28), "medium": (180, 83, 9)}
LABEL = {"NO_HIVIS": "No hi-vis vest", "NO_HARD_HAT": "No hard hat in racking",
         "PEDESTRIAN_IN_FORKLIFT_LANE": "Pedestrian in forklift lane"}


def _font(size, bold=True):
    p = f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def _px(box, w, h):
    y0, x0, y1, x1 = box
    return int(x0 / 1000 * w), int(y0 / 1000 * h), int(x1 / 1000 * w), int(y1 / 1000 * h)


def _mosaic(img: Image.Image, box: tuple[int, int, int, int], block: int = 7) -> None:
    """Coarse pixelation of a head: a face can't be recognised, but the colour of a hard hat still shows."""
    region = img.crop(box)
    small = region.resize((max(1, region.width // block), max(1, region.height // block)), Image.BILINEAR)
    img.paste(small.resize(region.size, Image.NEAREST), box[:2])


def hide_heads(img: Image.Image, people) -> None:
    w, h = img.size
    for p in people:
        x0, y0, x1, y1 = _px(p.box, w, h)
        _mosaic(img, (max(0, x0 - 4), max(0, y0 - 4), min(w, x1 + 4), min(h, y0 + int((y1 - y0) * 0.32))))


def snapshot(res: ClipResult, inc: Incident, out: Path) -> Path:
    """The incident frame with every person's head blurred, the person and forklift outlined."""
    png = dict(res.frames)[inc.snapshot_t]
    img = Image.open(png).convert("RGB")
    w, h = img.size
    hide_heads(img, res.readings[inc.snapshot_t].people)  # privacy: everyone in the frame, not just the subject
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = _px(inc.snapshot_box, w, h)
    d.rectangle((x0 - 4, y0 - 4, x1 + 4, y1 + 4), outline=SEV[inc.severity], width=4)
    fl = res.readings[inc.snapshot_t].forklift
    if inc.code == "PEDESTRIAN_IN_FORKLIFT_LANE" and fl:
        d.rectangle(_px(fl, w, h), outline=(250, 204, 21), width=3)
    text = f"{LABEL.get(inc.code, inc.code)} · {inc.start_s:.0f}-{inc.end_s:.0f}s"
    d.rectangle((0, 0, d.textlength(text, font=_font(16)) + 16, 26), fill=SEV[inc.severity])
    d.text((8, 4), text, font=_font(16), fill="white")
    img.save(out)
    return out


def contact_sheet(results: list[ClipResult], snaps: dict[tuple[str, int], Path], out: Path) -> Path:
    tw, th = 400, 225
    rows = []
    for r in results:
        imgs = [snaps[(r.clip, k)] for k in range(len(r.incidents))] or [dict(r.frames)[r.frames[len(r.frames) // 2][0]]]
        rows.append((r, imgs[:2]))
    sheet = Image.new("RGB", (2 * (tw + 20) + 260, len(rows) * (th + 30) + 20), "white")
    d = ImageDraw.Draw(sheet)
    for i, (r, imgs) in enumerate(rows):
        y = 20 + i * (th + 30)
        d.text((20, y + 6), r.clip, font=_font(20), fill=(31, 41, 55))
        bw = d.textlength(r.verdict, font=_font(14, False)) + 20
        d.rounded_rectangle((20, y + 40, 20 + bw, y + 66), 12, fill=COLORS[r.verdict])
        d.text((30, y + 44), r.verdict, font=_font(14, False), fill="white")
        d.text((20, y + 80), f"{len(r.incidents)} incident(s)", font=_font(14, False), fill=(75, 85, 99))
        for k, p in enumerate(imgs):
            im = Image.open(p).convert("RGB")
            if not r.incidents:  # a clean clip: still hide heads before the frame leaves the system
                hide_heads(im, r.readings[r.frames[len(r.frames) // 2][0]].people)
            im.thumbnail((tw, th))
            sheet.paste(im, (260 + k * (tw + 20), y))
    sheet.save(out, optimize=True)
    return out


def write_reports(results: list[ClipResult], out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    (out / "snapshots").mkdir(parents=True, exist_ok=True)
    snaps = {}
    for r in results:
        for k, inc in enumerate(r.incidents):
            snaps[(r.clip, k)] = snapshot(r, inc, out / "snapshots" / f"{r.clip}_{k + 1}_{inc.code.lower()}.png")
    log = out / "incident_log.csv"
    with log.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["camera", "code", "severity", "track", "zone", "start_s", "end_s", "seconds", "rule", "snapshot"])
        for r in results:
            for k, i in enumerate(r.incidents):
                w.writerow([i.clip, i.code, i.severity, i.person, i.zone,
                            i.start_s, i.end_s, i.seconds, i.text, snaps[(r.clip, k)].name])
    counts = {k: sum(r.verdict == k for r in results) for k in (CLEAR, COACHING, INCIDENT, REVIEW)}
    body = [f"# Site safety check · {len(results)} camera clips", "",
            f"**{counts[INCIDENT]} incident · {counts[COACHING]} coaching · {counts[CLEAR]} clear"
            + (f" · {counts[REVIEW]} to watch" if counts[REVIEW] else "") + "**", "",
            "People are tracked as numbers within a clip only; nobody is identified, and every head is pixelated in "
            "the snapshots.", "", "![Contact sheet](contact_sheet.png)", ""]
    for r in sorted(results, key=lambda r: [INCIDENT, REVIEW, COACHING, CLEAR].index(r.verdict)):
        body.append(f"## {r.clip} · {r.verdict} ({r.meta.duration_s:.0f} s, {len(r.frames)} frames checked)")
        for k, i in enumerate(r.incidents):
            body.append(f"- **{LABEL.get(i.code, i.code)}** ({i.severity}): person {i.person}, "
                        f"{i.start_s:.0f}-{i.end_s:.0f}s ({i.seconds:.0f} s) in {i.zone.replace('_', ' ')}. "
                        f"Rule: {i.text}. [snapshot](snapshots/{snaps[(r.clip, k)].name})")
        if not r.incidents:
            body.append("- No breaches")
        body += [f"- _{n}_" for n in r.notes]
        body.append("")
    rep = out / "safety_report.md"
    rep.write_text("\n".join(body))
    sheet = contact_sheet(results, snaps, out / "contact_sheet.png")
    return {"log": log, "report": rep, "sheet": sheet}
