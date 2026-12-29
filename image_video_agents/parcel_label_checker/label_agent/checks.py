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


def smudge_score(path) -> float:
    """Lowest edge sharpness per unit of ink across a grid of tiles that hold text or barcode.

    A crisp label scores about 1 or more in every tile; a wet or smudged patch drops close to 0 there,
    even when the rest of the photo is sharp (so a whole-image blur score would miss it).
    """
    from PIL import Image, ImageChops, ImageFilter, ImageStat

    g = Image.open(path).convert("L")
    g.thumbnail((600, 600))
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
    return round(min(vals), 3) if vals else 0.0
