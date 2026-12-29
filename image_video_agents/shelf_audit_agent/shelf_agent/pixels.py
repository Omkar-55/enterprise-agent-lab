"""Deterministic shelf reading with Pillow: find shelf edges, find empty gaps, map gaps to planogram slots.

This is the second, independent signal next to the vision model. It is a heuristic built for
straight-on bay photos (the kind merchandising apps ask reps to take); production would use a
trained shelf/product detector behind the same interface.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageStat

WORK_W = 800  # analyse at this width


@dataclass
class Gap:
    shelf: int  # 1 = top
    x0: int  # in original image pixels
    x1: int
    y0: int
    y1: int
    cm0: float
    cm1: float
    missing: dict[str, float] = field(default_factory=dict)  # sku -> facings missing


@dataclass
class PixelRead:
    width: int
    height: int
    brightness: float
    shelf_edges: list[tuple[int, int]]  # (top, bottom) in original pixels
    gaps: list[Gap]
    bay_x0: int
    bay_x1: int
    warnings: list[str] = field(default_factory=list)
    off_colour: list[tuple[int, str, int, tuple]] = field(default_factory=list)  # (shelf, sku, facing no., seen RGB)


def _row_stats(img: Image.Image):
    w, h = img.size
    px = img.load()
    rows = []
    for y in range(h):
        row = [px[x, y] for x in range(0, w, 2)]
        med = tuple(sorted(c[i] for c in row)[len(row) // 2] for i in range(3))
        near = sum(1 for c in row if sum(abs(c[i] - med[i]) for i in range(3)) < 40) / len(row)
        lum = 0.299 * med[0] + 0.587 * med[1] + 0.114 * med[2]
        rows.append((near, lum, med))
    return rows


def _close(a, b, tol=45):
    return sum(abs(a[i] - b[i]) for i in range(3)) < tol


def read_shelves(path: str | Path, planogram: dict) -> PixelRead:
    orig = Image.open(path).convert("RGB")
    W, H = orig.size
    s = WORK_W / W
    img = orig.resize((WORK_W, int(H * s)))
    w, h = img.size
    px = img.load()
    rows = _row_stats(img)
    brightness = ImageStat.Stat(img.convert("L")).mean[0]
    wall_lum = sorted(r[1] for r in rows)[int(len(rows) * 0.75)]  # the wall is the bright majority

    # 1. Shelf edges: mostly uniform rows (price tags allowed) clearly darker than the wall,
    #    with product rows above them.
    bands, y = [], 0
    while y < h:
        if rows[y][0] > 0.7 and rows[y][1] < 0.65 * wall_lum:
            y0 = y
            while y < h and rows[y][0] > 0.7 and rows[y][1] < 0.65 * wall_lum:
                y += 1
            if 3 <= y - y0 <= 40:
                bands.append((y0, y))
        y += 1
    edges = []
    for b0, b1 in bands:
        above = rows[max(0, b0 - 60):b0]
        if any(r[0] < 0.7 for r in above):  # something that is not wall sits on this edge
            edges.append((b0, b1))
    warnings = []
    n_plan = len(planogram["shelves"])
    if len(edges) != n_plan:
        warnings.append(f"Found {len(edges)} shelf edges, planogram has {n_plan}; gap mapping may be off")

    # 2. Per shelf: wall colour from the strip just above the tallest product, then empty columns.
    shelf_cols = []
    prev_bottom = 0
    for top, _bottom in edges:
        y_hi = prev_bottom + int((top - prev_bottom) * 0.55)  # lower part of the shelf space only
        y_lo = top - 3
        wall = rows[prev_bottom + 2][2] if prev_bottom else rows[max(0, top - (top - prev_bottom) + 2)][2]
        wall = max((rows[y][2] for y in range(prev_bottom, y_hi) if rows[y][0] > 0.9),
                   key=lambda c: sum(c), default=wall)
        empty = []
        for x in range(w):
            col = [px[x, yy] for yy in range(y_hi, y_lo)]
            empty.append(sum(_close(c, wall) for c in col) / max(1, len(col)) > 0.9)
        shelf_cols.append((y_hi, y_lo, empty))
        prev_bottom = _bottom

    # 3. Bay extent: outermost columns holding product on any shelf.
    filled = [x for _, _, e in shelf_cols for x, is_empty in enumerate(e) if not is_empty]
    bx0, bx1 = (min(filled), max(filled)) if filled else (0, w - 1)
    cm_per_px = planogram["shelf_width_cm"] / max(1, bx1 - bx0)

    # 4. Gaps of at least 3 cm inside the bay, mapped to planogram slots.
    gaps: list[Gap] = []
    for si, (y_hi, y_lo, empty) in enumerate(shelf_cols):
        x = bx0
        while x <= bx1:
            if empty[x]:
                g0 = x
                while x <= bx1 and empty[x]:
                    x += 1
                cm0, cm1 = (g0 - bx0) * cm_per_px, (x - bx0) * cm_per_px
                if cm1 - cm0 >= 3:
                    g = Gap(si + 1, int(g0 / s), int(x / s), int(y_hi / s), int(y_lo / s), round(cm0, 1), round(cm1, 1))
                    if si < n_plan:
                        g.missing = _map_to_slots(planogram["shelves"][si]["slots"], cm0, cm1)
                    gaps.append(g)
            x += 1
    # 5. Each planned facing's colour against the planogram's pack colour: a competitor's box or another product
    #    in the slot shows up here even when the model reports the slot as on plan.
    off = []
    for si, (y_hi, y_lo, empty) in enumerate(shelf_cols[:n_plan]):
        pos = 0.0
        for slot in planogram["shelves"][si]["slots"]:
            for k in range(slot["facings"]):
                c0 = bx0 + (pos + (k + 0.3) * slot["width_cm"]) / cm_per_px
                c1 = bx0 + (pos + (k + 0.7) * slot["width_cm"]) / cm_per_px
                xs = [x for x in range(int(c0), int(c1) + 1) if 0 <= x < w and not empty[x]]
                if "color" in slot and len(xs) > (c1 - c0) * 0.6:
                    pix = [px[x, y] for x in xs for y in range(y_hi, y_lo, 2)]
                    med = tuple(sorted(c[i] for c in pix)[len(pix) // 2] for i in range(3))
                    if sum(abs(med[i] - slot["color"][i]) for i in range(3)) > 150:
                        off.append((si + 1, slot["sku"], k + 1, med))
            pos += slot["facings"] * slot["width_cm"]
    if brightness < 70:
        warnings.append(f"Photo is dark (mean brightness {brightness:.0f}); ask for a retake")
    return PixelRead(W, H, round(brightness, 1), [(int(a / s), int(b / s)) for a, b in edges], gaps,
                     int(bx0 / s), int(bx1 / s), warnings, off)


def _map_to_slots(slots: list[dict], cm0: float, cm1: float) -> dict[str, float]:
    out, pos = {}, 0.0
    for slot in slots:
        span = slot["facings"] * slot["width_cm"]
        overlap = max(0.0, min(cm1, pos + span) - max(cm0, pos))
        if overlap / slot["width_cm"] >= 0.5:
            out[slot["sku"]] = round(overlap / slot["width_cm"], 1)
        pos += span
    return out
