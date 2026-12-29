"""Deterministic photo facts: capture time, GPS, sharpness, brightness, perceptual hash."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageStat


@dataclass
class PhotoMeta:
    path: Path
    taken: datetime | None
    lat: float | None
    lon: float | None
    sharpness: float
    brightness: float
    hash: int


def _gps(exif) -> tuple[float | None, float | None]:
    g = exif.get_ifd(0x8825)
    if not g or 2 not in g or 4 not in g:
        return None, None

    def deg(v, ref):
        d, m, s = (float(x) for x in v)
        val = d + m / 60 + s / 3600
        return -val if ref in ("S", "W") else val

    return deg(g[2], g.get(1, "N")), deg(g[4], g.get(3, "E"))


def dhash(img: Image.Image, size: int = 16) -> int:
    px = img.convert("L").resize((size + 1, size), Image.LANCZOS).tobytes()
    bits = 0
    for y in range(size):
        for x in range(size):
            bits = (bits << 1) | (px[y * (size + 1) + x] > px[y * (size + 1) + x + 1])
    return bits


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def read_meta(path: str | Path) -> PhotoMeta:
    path = Path(path)
    img = Image.open(path)
    exif = img.getexif()
    raw = exif.get_ifd(0x8769).get(0x9003)
    try:
        taken = datetime.strptime(str(raw), "%Y:%m:%d %H:%M:%S") if raw else None
    except ValueError:
        taken = None
    lat, lon = _gps(exif)
    grey = img.convert("L")
    grey.thumbnail((800, 800))
    light = ImageStat.Stat(ImageChops.difference(grey, grey.filter(ImageFilter.GaussianBlur(1.5)))).mean[0]
    heavy = ImageStat.Stat(ImageChops.difference(grey, grey.filter(ImageFilter.GaussianBlur(8)))).mean[0]
    return PhotoMeta(path, taken, lat, lon, round(light / heavy if heavy else 0, 3),
                     round(ImageStat.Stat(grey).mean[0], 1), dhash(img))


def distance_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
