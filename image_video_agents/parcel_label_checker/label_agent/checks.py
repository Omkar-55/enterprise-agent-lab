"""Deterministic label checks: tracking-number check digit, pincode, weight, required marks, label swaps."""
from __future__ import annotations

import re

S10 = re.compile(r"^([A-Z]{2})(\d{8})(\d)([A-Z]{2})$")
WEIGHTS = (8, 6, 4, 2, 3, 5, 9, 7)


def s10_check_digit(serial: str) -> int:
    """UPU S10 check digit for an 8-digit serial number."""
    c = 11 - sum(int(d) * w for d, w in zip(serial, WEIGHTS)) % 11
    return {10: 0, 11: 5}.get(c, c)


def normalise_tracking(s: str) -> str:
    return re.sub(r"[\s\-]", "", (s or "").upper())


def tracking_problem(s: str) -> str | None:
    t = normalise_tracking(s)
    m = S10.match(t)
    if not m:
        return f"'{s}' is not a valid tracking number format (2 letters, 9 digits, 2 letters)"
    if int(m.group(3)) != s10_check_digit(m.group(2)):
        return f"{t} fails its check digit (expected {s10_check_digit(m.group(2))}): misprint or typo"
    return None


def weight_problem(label_kg: float | None, scale_kg: float, pct: float, min_kg: float) -> str | None:
    if label_kg is None:
        return "no weight printed on the label"
    if abs(label_kg - scale_kg) > max(pct * scale_kg, min_kg):
        return f"label says {label_kg:.2f} kg, the dock scale says {scale_kg:.2f} kg"
    return None


def name_key(s: str) -> str:
    return re.sub(r"[^a-z]", "", (s or "").lower())


def same_person(label_name: str, order_name: str) -> bool:
    """'ANIKA RAO', 'Anika Rao.' and 'A. Rao' all match 'Anika Rao'; 'Anil Rao' and 'B. Rao' don't."""
    if name_key(label_name) == name_key(order_name):
        return True
    a = re.findall(r"[a-z]+", (label_name or "").lower())
    b = re.findall(r"[a-z]+", (order_name or "").lower())
    if len(a) < 2 or len(b) < 2 or a[-1] != b[-1]:
        return False
    return a[0] == b[0] or (len(a[0]) == 1 and a[0] == b[0][0]) or (len(b[0]) == 1 and b[0] == a[0][0])


def digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def smudge_score(path) -> float:
    """Lowest edge sharpness per unit of ink across the tiles that hold text or barcode (see sharpness_tiles)."""
    return sharpness_tiles(path)[0]


def sharpness_tiles(path) -> tuple[float, float]:
    """(lowest, median) edge sharpness per unit of ink across a grid of tiles that hold text or barcode.

    A crisp label scores about 1 or more in every tile. A wet or smudged patch drops close to 0 in its tiles
    while the median stays high; motion blur pulls the median down everywhere. Contrast is stretched first,
    so a photo taken in dim light isn't mistaken for a blurred one.
    """
    from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat

    g = Image.open(path).convert("L")
    g.thumbnail((600, 600))
    g = ImageOps.autocontrast(g, cutoff=1)
    W, H, n = g.width, g.height, 8
    vals = []
    for i in range(n):
        for j in range(n):
            t = g.crop((i * W // n, j * H // n, (i + 1) * W // n, (j + 1) * H // n))
            ink = sum(t.histogram()[:80]) / (t.width * t.height)
            if ink < 0.03:
                continue
            edge = ImageStat.Stat(ImageChops.difference(t, t.filter(ImageFilter.GaussianBlur(1.5)))).mean[0]
            vals.append(edge / (ink * 100))
    if not vals:
        return 0.0, 0.0
    vals.sort()
    return round(vals[0], 3), round(vals[len(vals) // 2], 3)


def barcode_transitions(path) -> int:
    """Most dark/light changes along any one row: a visible barcode gives well over 100; glare across it
    or heavy blur leaves far fewer, because the bars run together or wash out."""
    from PIL import Image, ImageOps

    g = Image.open(path).convert("L")
    g.thumbnail((800, 800))
    g = ImageOps.autocontrast(g, cutoff=1)
    W, H = g.size
    px = g.tobytes()
    best = 0
    for y in range(H):
        row = px[y * W:(y + 1) * W]
        best = max(best, sum(1 for x in range(1, W) if (row[x] < 100) != (row[x - 1] < 100)))
    return best


def red_mark_fraction(path) -> float:
    """Share of strongly red pixels. Lithium battery and fragile marks are printed in red; a label the model says
    carries one, with no red on it, needs a person to look."""
    from PIL import Image
    im = Image.open(path).convert("RGB")
    im.thumbnail((500, 500))
    px = im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()
    px = list(px)
    return sum(1 for r, g, b in px if r > 140 and g < 90 and b < 90 and r - g > 80) / max(1, len(px))
