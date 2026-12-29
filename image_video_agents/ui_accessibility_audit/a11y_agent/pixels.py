"""WCAG maths on pixels: relative luminance, contrast ratio, colour estimation inside a box, and a
suggested colour that passes. No model involved."""
from __future__ import annotations

from PIL import Image


def _lin(c: float) -> float:
    c /= 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(rgb) -> float:
    r, g, b = rgb[:3]
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast(a, b) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def hexcolor(rgb) -> str:
    return "#%02X%02X%02X" % tuple(int(v) for v in rgb[:3])


def _median(px):
    return tuple(sorted(p[i] for p in px)[len(px) // 2] for i in range(3))


def box_px(box_1000, size):
    W, H = size
    y0, x0, y1, x1 = box_1000
    return int(x0 / 1000 * W), int(y0 / 1000 * H), int(x1 / 1000 * W), int(y1 / 1000 * H)


def text_colors(img: Image.Image, box_1000) -> tuple[tuple, tuple]:
    """Background = median of the box's outer ring; foreground = mean of the pixels most unlike it
    (the glyph strokes). Anti-aliasing makes stroke edges lighter, so only the strongest 3% count."""
    x0, y0, x1, y1 = box_px(box_1000, img.size)
    crop = img.crop((x0, y0, x1, y1)).convert("RGB")
    w, h = crop.size
    px = crop.load()
    ring = [px[x, y] for x in range(w) for y in (0, 1, h - 2, h - 1)] + [px[x, y] for y in range(h) for x in (0, 1, w - 2, w - 1)]
    bg = _median(ring)
    allp = [px[x, y] for y in range(h) for x in range(w)]
    allp.sort(key=lambda p: -sum(abs(p[i] - bg[i]) for i in range(3)))
    ink = allp[: max(1, len(allp) * 3 // 100)]
    if sum(abs(ink[0][i] - bg[i]) for i in range(3)) < 20:
        return bg, bg  # nothing drawn
    fg = tuple(sum(p[i] for p in ink) / len(ink) for i in range(3))
    return fg, bg


def border_colors(img: Image.Image, box_1000) -> tuple[tuple, tuple]:
    """For a control (input, button): its edge colour vs the page just outside it (WCAG 1.4.11)."""
    x0, y0, x1, y1 = box_px(box_1000, img.size)
    rgb = img.convert("RGB")
    px = rgb.load()
    W, H = rgb.size
    mid_y = (y0 + y1) // 2
    edge = [px[x, mid_y] for x in range(x0, min(x0 + 6, W))] + [px[(x0 + x1) // 2, y] for y in range(y0, min(y0 + 6, H))]
    outside = [px[max(0, x0 - k), mid_y] for k in range(4, 10)] + [px[(x0 + x1) // 2, max(0, y0 - k)] for k in range(4, 10)]
    bg = _median(outside)
    edge.sort(key=lambda p: -sum(abs(p[i] - bg[i]) for i in range(3)))
    return edge[0], bg


def suggest(fg, bg, target: float) -> tuple[str, float]:
    """Darken (on light backgrounds) or lighten (on dark) the foreground until it passes."""
    toward = (0, 0, 0) if luminance(bg) > 0.4 else (255, 255, 255)
    c = list(fg)
    for k in range(1, 101):
        t = k / 100
        c = [fg[i] + (toward[i] - fg[i]) * t for i in range(3)]
        if contrast(c, bg) >= target:
            break
    return hexcolor(c), round(contrast(c, bg), 2)
