"""Measure bars straight from the screenshot, so a typed-over data label can't hide a wrong bar."""
from __future__ import annotations

from pathlib import Path

from PIL import Image


def bar_heights(path: str | Path, rgb: tuple[int, int, int], tol: int = 40, min_width: int = 6) -> list[tuple[int, int]]:
    """(x_centre, height_px) for each run of columns filled with the series colour, left to right."""
    img = Image.open(path).convert("RGB")
    W, H = img.size
    px = img.load()

    def hit(c):
        return all(abs(a - b) <= tol for a, b in zip(c, rgb))

    heights = []
    for x in range(W):
        heights.append(sum(1 for y in range(0, H, 1) if hit(px[x, y])))
    bars, start = [], None
    for x, h in enumerate(heights + [0]):
        if h > 4 and start is None:
            start = x
        elif h <= 4 and start is not None:
            if x - start >= min_width:
                seg = sorted(heights[start:x])
                bars.append(((start + x) // 2, seg[len(seg) // 2]))
            start = None
    return bars


def height_outliers(values: list[float], heights: list[int], y_min: float, tol_pct: float) -> list[tuple[int, float]]:
    """Bars whose drawn height disagrees with their label, given the axis baseline.

    Heights should be proportional to (value - y_min). The scale is the median ratio, so one wrong bar
    can't drag it. Returns (index, % off).
    """
    pairs = [(i, h / (v - y_min)) for i, (v, h) in enumerate(zip(values, heights)) if v - y_min > 0]
    if len(pairs) < 2:
        return []
    k = sorted(r for _, r in pairs)[len(pairs) // 2]
    out = []
    for i, r in pairs:
        off = 100 * (r - k) / k
        if abs(off) > tol_pct:
            out.append((i, round(off, 1)))
    return out
