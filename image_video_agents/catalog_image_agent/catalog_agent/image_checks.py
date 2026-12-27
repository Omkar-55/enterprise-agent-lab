"""Deterministic image checks with Pillow. Free, fast, explainable.

These catch most marketplace rejections (size, aspect, background, framing,
blur) before any model is called, and give a second opinion on color.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageStat

WHITE_MIN = 242  # a pixel counts as white background if every channel >= this

NAMED_COLORS = {
    "black": (25, 25, 25), "white": (245, 245, 245), "grey": (128, 128, 128), "silver": (192, 192, 192),
    "red": (200, 30, 40), "maroon": (120, 20, 30), "orange": (240, 130, 30), "yellow": (240, 210, 40),
    "green": (40, 150, 70), "olive": (110, 120, 40), "teal": (20, 130, 130), "blue": (40, 90, 210),
    "navy": (25, 35, 90), "purple": (120, 50, 160), "pink": (235, 120, 170), "brown": (120, 75, 40),
    "beige": (220, 200, 165),
}
COLOR_FAMILIES = {  # names a merchandiser would accept as "the same color"
    "grey": {"grey", "gray", "silver", "charcoal"}, "silver": {"silver", "grey", "gray", "steel"},
    "navy": {"navy", "blue", "dark blue", "midnight"}, "blue": {"blue", "navy", "royal blue", "sky blue"},
    "red": {"red", "crimson", "maroon"}, "maroon": {"maroon", "red", "burgundy"},
    "black": {"black", "charcoal", "jet black"}, "white": {"white", "off-white", "ivory"},
    "green": {"green", "olive", "forest green", "teal"}, "brown": {"brown", "tan", "beige"},
}


@dataclass
class ImageMetrics:
    width: int
    height: int
    file_kb: float
    aspect: float
    white_border_ratio: float
    product_fill: float
    product_bbox: tuple[int, int, int, int] | None
    dominant_color: str
    sharpness: float


@dataclass
class Issue:
    code: str
    message: str
    fixable: bool = False  # can remediate.py fix it without a reshoot?


@dataclass
class ImageReport:
    metrics: ImageMetrics
    issues: list[Issue] = field(default_factory=list)


def _is_white(px) -> bool:
    return all(c >= WHITE_MIN for c in px[:3])


def nearest_color(rgb: tuple[float, float, float]) -> str:
    return min(NAMED_COLORS, key=lambda n: sum((a - b) ** 2 for a, b in zip(rgb, NAMED_COLORS[n])))


def same_color_family(a: str, b: str) -> bool:
    a, b = a.lower().strip(), b.lower().strip()
    if a == b or a in b or b in a:
        return True
    return b in COLOR_FAMILIES.get(a, set()) or a in COLOR_FAMILIES.get(b, set())


def measure(path: str | Path) -> ImageMetrics:
    path = Path(path)
    img = Image.open(path).convert("RGB")
    w, h = img.size
    small = img.copy()
    small.thumbnail((400, 400))
    sw, sh = small.size
    px = small.load()

    border = [px[x, y] for x in range(sw) for y in (0, 1, sh - 2, sh - 1)]
    border += [px[x, y] for y in range(sh) for x in (0, 1, sw - 2, sw - 1)]
    white_border_ratio = sum(_is_white(p) for p in border) / len(border)

    # Product = pixels that differ from the background. Background is white if the
    # border is mostly white, else the median border color.
    if white_border_ratio > 0.5:
        bg = (255, 255, 255)
    else:
        bg = tuple(sorted(c[i] for c in border)[len(border) // 2] for i in range(3))
    mask = Image.new("L", small.size, 0)
    mp = mask.load()
    fg_pixels = []
    for y in range(sh):
        for x in range(sw):
            p = px[x, y]
            if sum(abs(p[i] - bg[i]) for i in range(3)) > 45:
                mp[x, y] = 255
                fg_pixels.append(p)
    bbox = mask.getbbox()
    if bbox:
        bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
        fill = max(bw / sw, bh / sh)  # marketplaces measure the longest side
        sx, sy = w / sw, h / sh
        full_bbox = (int(bbox[0] * sx), int(bbox[1] * sy), int(bbox[2] * sx), int(bbox[3] * sy))
    else:
        fill, full_bbox = 0.0, None
    if fg_pixels:
        mean = tuple(sum(p[i] for p in fg_pixels) / len(fg_pixels) for i in range(3))
        dominant = nearest_color(mean)
    else:
        dominant = "unknown"
    # Sharpness: how much a light blur changes the image, relative to a heavy blur.
    # A soft image barely changes under a light blur, so the ratio drops. Scale-free.
    grey = img.convert("L")
    grey.thumbnail((800, 800))
    light = ImageStat.Stat(ImageChops.difference(grey, grey.filter(ImageFilter.GaussianBlur(1.5)))).mean[0]
    heavy = ImageStat.Stat(ImageChops.difference(grey, grey.filter(ImageFilter.GaussianBlur(8)))).mean[0]
    sharpness = light / heavy if heavy else 0.0
    return ImageMetrics(w, h, path.stat().st_size / 1024, w / h, round(white_border_ratio, 3),
                        round(fill, 3), full_bbox, dominant, round(sharpness, 3))


def check_image(path: str | Path, rules: dict, min_sharpness: float = 0.08) -> ImageReport:
    m = measure(path)
    r = ImageReport(m)
    short = min(m.width, m.height)
    if short < rules["min_side_px"]:
        # Upscaling a small photo does not pass a human quality check; needs a new asset.
        r.issues.append(Issue("LOW_RESOLUTION", f"Shortest side {short}px < {rules['min_side_px']}px"))
    if abs(m.aspect - 1) > rules["square_tolerance"]:
        r.issues.append(Issue("NOT_SQUARE", f"Aspect ratio {m.aspect:.2f}, needs ~1:1", fixable=True))
    if m.white_border_ratio < rules["min_white_border_ratio"]:
        r.issues.append(Issue("BACKGROUND_NOT_WHITE",
                              f"Only {m.white_border_ratio:.0%} of the border is pure white", fixable=True))
    if m.product_fill < rules["min_product_fill"]:
        r.issues.append(Issue("PRODUCT_TOO_SMALL",
                              f"Product fills {m.product_fill:.0%} of the frame, needs {rules['min_product_fill']:.0%}",
                              fixable=True))
    if m.file_kb > rules["max_file_kb"]:
        r.issues.append(Issue("FILE_TOO_LARGE", f"{m.file_kb:.0f} KB > {rules['max_file_kb']} KB", fixable=True))
    if m.sharpness < min_sharpness:
        r.issues.append(Issue("BLURRY", f"Sharpness {m.sharpness:.3f} < {min_sharpness}"))
    return r
