"""Free, deterministic photo checks: is this the catalog image sent back to us, and is it usable?"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageStat


def dhash(path: str | Path, size: int = 16) -> int:
    """Difference hash: survives resizing and recompression, so a downloaded catalog image still matches."""
    img = Image.open(path).convert("L").resize((size + 1, size), Image.LANCZOS)
    px = img.tobytes()
    bits = 0
    for y in range(size):
        for x in range(size):
            bits = (bits << 1) | (px[y * (size + 1) + x] > px[y * (size + 1) + x + 1])
    return bits


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


@dataclass
class PhotoFacts:
    path: Path
    width: int
    height: int
    brightness: float
    sharpness: float
    hash: int


def photo_facts(path: str | Path) -> PhotoFacts:
    path = Path(path)
    img = Image.open(path)
    grey = img.convert("L")
    grey.thumbnail((800, 800))
    light = ImageStat.Stat(ImageChops.difference(grey, grey.filter(ImageFilter.GaussianBlur(1.5)))).mean[0]
    heavy = ImageStat.Stat(ImageChops.difference(grey, grey.filter(ImageFilter.GaussianBlur(8)))).mean[0]
    return PhotoFacts(path, img.width, img.height, round(ImageStat.Stat(grey).mean[0], 1),
                      round(light / heavy if heavy else 0, 3), dhash(path))


def catalog_match(f: PhotoFacts, catalog_hashes: dict[str, int], max_distance: int = 20) -> tuple[str, int] | None:
    """Closest catalog image within max_distance bits (of 256), or None."""
    best = min(((sku, hamming(f.hash, h)) for sku, h in catalog_hashes.items()), key=lambda x: x[1], default=None)
    return best if best and best[1] <= max_distance else None


def quality_issues(f: PhotoFacts) -> list[str]:
    out = []
    if f.brightness < 50:
        out.append(f"too dark (brightness {f.brightness:.0f})")
    if f.sharpness < 0.08:
        out.append("too blurred")
    if min(f.width, f.height) < 480:
        out.append(f"low resolution {f.width}x{f.height}")
    return out
