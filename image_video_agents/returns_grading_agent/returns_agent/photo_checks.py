"""Free, deterministic photo checks: is this the catalog image sent back to us, and is it usable?"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat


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


def _dhash_img(img: Image.Image, size: int = 16) -> int:
    g = img.convert("L").resize((size + 1, size), Image.LANCZOS)
    px = g.tobytes()
    bits = 0
    for y in range(size):
        for x in range(size):
            bits = (bits << 1) | (px[y * (size + 1) + x] > px[y * (size + 1) + x + 1])
    return bits


def _centre(img: Image.Image, f: float) -> Image.Image:
    w, h = img.size
    dx, dy = int(w * (1 - f) / 2), int(h * (1 - f) / 2)
    return img.crop((dx, dy, w - dx, h - dy))


def _trim_border(img: Image.Image) -> Image.Image:
    """Drop a flat black frame around a photo (shown on a phone and screenshotted). A white frame is left
    alone here, because our catalog images are themselves on white."""
    g = img.convert("L")
    c = g.getpixel((0, 0))
    if c >= 30:
        return img
    box = ImageChops.difference(g, Image.new("L", g.size, c)).point(lambda v: 255 if v > 25 else 0).getbbox()
    return img.crop(box) if box and (box[2] - box[0]) * (box[3] - box[1]) > 0.3 * g.width * g.height else img


def colour_hist(img: Image.Image) -> list[float]:
    """8 bins per channel, normalised: a copy of our image keeps its white studio background."""
    h = img.convert("RGB").resize((128, 128)).histogram()
    out = []
    for c in range(3):
        ch = h[c * 256:(c + 1) * 256]
        tot = sum(ch) or 1
        out += [sum(ch[i * 32:(i + 1) * 32]) / tot for i in range(8)]
    return out


def hist_distance(a: list[float], b: list[float]) -> float:
    return sum(abs(x - y) for x, y in zip(a, b))


def catalog_entry(img: Image.Image) -> dict:
    return {"hashes": stored_hashes(img), "hist": colour_hist(img)}


def stored_hashes(img: Image.Image) -> list[int]:
    """What we keep for each catalog image: the image and a few centre crops."""
    img = _trim_border(img.convert("RGB"))
    return [_dhash_img(_centre(img, f)) for f in (1.0, 0.9, 0.8, 0.75)]


def probe_hashes(img: Image.Image) -> list[int]:
    """What a customer photo is tried as: centre crops, mirrored, and small rotations back."""
    img = _trim_border(img.convert("RGB"))
    out = []
    for f in (1.0, 0.9, 0.85, 0.8, 0.75, 0.7):
        c = _centre(img, f)
        out += [_dhash_img(c), _dhash_img(ImageOps.mirror(c))]
    for a in (-8, -4, 4, 8):
        out.append(_dhash_img(_centre(img.rotate(a, resample=Image.BICUBIC, fillcolor=(255, 255, 255)), 0.8)))
    return out


@dataclass
class PhotoFacts:
    path: Path
    width: int
    height: int
    brightness: float
    sharpness: float
    hash: int
    probes: list[int] = None  # type: ignore[assignment]
    hist: list[float] = None  # type: ignore[assignment]


def photo_facts(path: str | Path) -> PhotoFacts:
    path = Path(path)
    img = Image.open(path)
    grey = img.convert("L")
    grey.thumbnail((800, 800))
    light = ImageStat.Stat(ImageChops.difference(grey, grey.filter(ImageFilter.GaussianBlur(1.5)))).mean[0]
    heavy = ImageStat.Stat(ImageChops.difference(grey, grey.filter(ImageFilter.GaussianBlur(8)))).mean[0]
    return PhotoFacts(path, img.width, img.height, round(ImageStat.Stat(grey).mean[0], 1),
                      round(light / heavy if heavy else 0, 3), dhash(path), probe_hashes(img),
                      colour_hist(img))


def catalog_match(f: PhotoFacts, catalog_hashes: dict, max_distance: int = 22,
                  max_hist: float = 1.0) -> tuple[str, int] | None:
    """Closest catalog image within max_distance bits (of 256), or None. Survives resizing, recompression,
    cropping, mirroring and small rotations, because the photo is tried as several variants. With a catalog
    entry from catalog_entry(), the colours must also match, so a big product that fills an honest photo
    the way it fills the studio shot isn't mistaken for a copy."""
    probes = f.probes or [f.hash]

    def dist(h):
        if isinstance(h, dict):
            if f.hist and hist_distance(f.hist, h["hist"]) > max_hist:
                return 256
            h = h["hashes"]
        hs = h if isinstance(h, list) else [h]
        return min(hamming(p, x) for p in probes for x in hs)

    best = min(((sku, dist(h)) for sku, h in catalog_hashes.items()), key=lambda x: x[1], default=None)
    return best if best and best[1] <= max_distance else None


def closer_product(f: PhotoFacts, catalog: dict, ordered: str, margin: float = 0.6) -> str | None:
    """Another catalog product whose colours are clearly closer to the photo than the ordered one's, or None."""
    if not f.hist or ordered not in catalog or not isinstance(catalog[ordered], dict):
        return None
    d = {sku: hist_distance(f.hist, e["hist"]) for sku, e in catalog.items() if isinstance(e, dict)}
    best = min(d, key=d.get)
    return best if best != ordered and d[ordered] - d[best] >= margin else None


def quality_issues(f: PhotoFacts) -> list[str]:
    out = []
    if f.brightness < 50:
        out.append(f"too dark (brightness {f.brightness:.0f})")
    if f.sharpness < 0.08:
        out.append("too blurred")
    if min(f.width, f.height) < 480:
        out.append(f"low resolution {f.width}x{f.height}")
    return out
