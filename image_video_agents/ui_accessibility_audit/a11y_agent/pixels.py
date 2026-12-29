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


def _ink_mask(img: Image.Image, width: int = 250):
    """Edges (text strokes, borders, icons) on a small copy: (mask, size). Edges rather than "differs from the page
    colour", so a gradient or photo background doesn't count as content."""
    from PIL import ImageFilter
    small = img.convert("L").copy()
    small.thumbnail((width, width * 4))
    e = small.filter(ImageFilter.FIND_EDGES).load()
    w, h = small.size
    return [[e[x, y] > 40 if 0 < x < w - 1 and 0 < y < h - 1 else False for x in range(w)] for y in range(h)], (w, h)


def label_ink_above(img: Image.Image, box_1000) -> float:
    """Share of ink pixels in the band just above a field, where a visible label sits."""
    W, H = img.size
    x0, y0, x1, y1 = box_px(box_1000, img.size)
    band = img.convert("RGB").crop((x0, max(0, y0 - int((y1 - y0) * 0.7)), x1, max(1, y0 - 2)))
    if band.width < 2 or band.height < 2:
        return 0.0
    px = band.load()
    page = _median([px[x, band.height - 1] for x in range(band.width)])
    n = sum(1 for y in range(band.height) for x in range(0, band.width, 2)
            if sum(abs(px[x, y][i] - page[i]) for i in range(3)) > 60)
    return n / max(1, band.height * band.width // 2)


def unlisted_ink(img: Image.Image, boxes_1000: list, pad: float = 0.015) -> float:
    """Share of what's drawn on the screen that lies outside every element the model listed."""
    mask, (w, h) = _ink_mask(img)
    cover = [[False] * w for _ in range(h)]
    for b in boxes_1000:
        y0, x0, y1, x1 = b
        for y in range(max(0, int((y0 / 1000 - pad) * h)), min(h, int((y1 / 1000 + pad) * h) + 1)):
            for x in range(max(0, int((x0 / 1000 - pad) * w)), min(w, int((x1 / 1000 + pad) * w) + 1)):
                cover[y][x] = True
    ink = [(x, y) for y in range(h) for x in range(w) if mask[y][x]]
    return sum(1 for x, y in ink if not cover[y][x]) / max(1, len(ink))
