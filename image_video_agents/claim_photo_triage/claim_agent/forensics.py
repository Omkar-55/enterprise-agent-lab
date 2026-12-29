"""Free, deterministic photo checks: reuse across claims, capture date vs incident, editing, quality.

None of these needs a model, and each one is explainable to a claims handler and an auditor.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat

EDITORS = ("photoshop", "lightroom", "snapseed", "gimp", "editor", "picsart", "facetune")


def dhash(path: str | Path, size: int = 16) -> int:
    """Difference hash: robust to resizing, recompression and light sharpening."""
    img = Image.open(path).convert("L").resize((size + 1, size), Image.LANCZOS)
    px = img.tobytes()  # one byte per pixel in L mode; works on every Pillow version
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
    """Drop a flat black or white frame (a photo shown on a phone and screenshotted, or letterboxed)."""
    g = img.convert("L")
    c = g.getpixel((0, 0))
    if 30 <= c <= 225:
        return img
    box = ImageChops.difference(g, Image.new("L", g.size, c)).point(lambda v: 255 if v > 25 else 0).getbbox()
    return img.crop(box) if box and (box[2] - box[0]) * (box[3] - box[1]) > 0.3 * g.width * g.height else img


def reuse_hashes(img: Image.Image) -> tuple[list[int], list[int]]:
    """Hashes for finding a reused photo that was cropped, rotated, mirrored or screenshotted.

    stored: the photo and a few centre crops, as kept in the index.
    probes: what a new photo is tried as: centre crops, mirrored, and small rotations back.
    Two photos match if any probe of one is close to any stored hash of the other.
    """
    img = _trim_border(img.convert("RGB"))
    stored = [_dhash_img(_centre(img, f)) for f in (1.0, 0.9, 0.8, 0.75)]
    probes = []
    for f in (1.0, 0.9, 0.85, 0.8, 0.75, 0.7):
        c = _centre(img, f)
        probes += [_dhash_img(c), _dhash_img(ImageOps.mirror(c))]
    for a in (-8, -4, 4, 8):
        probes.append(_dhash_img(_centre(img.rotate(a, resample=Image.BICUBIC), 0.8)))
    return stored, probes


def reuse_distance(a: "PhotoFacts", b: "PhotoFacts") -> int:
    return min(min(hamming(p, s) for p in a.probes for s in b.stored),
               min(hamming(p, s) for p in b.probes for s in a.stored))


@dataclass
class PhotoFacts:
    path: Path
    width: int
    height: int
    taken: datetime | None
    software: str
    brightness: float
    sharpness: float
    hash: int
    stored: list[int] = None  # type: ignore[assignment]
    probes: list[int] = None  # type: ignore[assignment]


def photo_facts(path: str | Path) -> PhotoFacts:
    path = Path(path)
    img = Image.open(path)
    exif = img.getexif()
    taken = None
    raw = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)
    if raw:
        try:
            taken = datetime.strptime(str(raw).strip(), "%Y:%m:%d %H:%M:%S")
        except ValueError:
            taken = None
    grey = img.convert("L")
    grey.thumbnail((800, 800))
    light = ImageStat.Stat(ImageChops.difference(grey, grey.filter(ImageFilter.GaussianBlur(1.5)))).mean[0]
    heavy = ImageStat.Stat(ImageChops.difference(grey, grey.filter(ImageFilter.GaussianBlur(8)))).mean[0]
    stored, probes = reuse_hashes(img)
    return PhotoFacts(path, img.width, img.height, taken, str(exif.get(0x0131, "") or ""),
                      round(ImageStat.Stat(grey).mean[0], 1), round(light / heavy if heavy else 0, 3), dhash(path),
                      stored, probes)


@dataclass
class Signal:
    code: str
    severity: str  # "fraud" | "quality" | "info"
    message: str


def photo_signals(f: PhotoFacts, incident: date, max_days_before: int = 0) -> list[Signal]:
    out: list[Signal] = []
    if f.taken is None:
        out.append(Signal("NO_CAPTURE_DATE", "info", f"{f.path.name}: no camera date in the file (common after messaging apps)"))
    elif (incident - f.taken.date()).days > max_days_before:
        out.append(Signal("PHOTO_BEFORE_INCIDENT", "fraud",
                          f"{f.path.name}: taken {f.taken:%d %b %Y}, {(incident - f.taken.date()).days} days before the reported incident"))
    if any(e in f.software.lower() for e in EDITORS):
        out.append(Signal("EDITED_PHOTO", "fraud", f"{f.path.name}: saved by editing software ({f.software})"))
    if f.brightness < 50:
        out.append(Signal("TOO_DARK", "quality", f"{f.path.name}: too dark to assess (brightness {f.brightness:.0f})"))
    if f.sharpness < 0.08:
        out.append(Signal("BLURRY", "quality", f"{f.path.name}: too blurred to assess"))
    if min(f.width, f.height) < 480:
        out.append(Signal("LOW_RESOLUTION", "quality", f"{f.path.name}: {f.width}x{f.height}"))
    return out


def find_reuse(facts_by_claim: dict[str, list[PhotoFacts]], filed_on: dict[str, object],
               max_distance: int = 22) -> dict[str, list[Signal]]:
    """Near-duplicate photos submitted on different claims, also after cropping, small rotations, mirroring
    or a screenshot frame. The later claim gets a fraud signal; the
    earlier one only an info note, since its customer may be the victim of the copy. In production
    the index holds the insurer's photo history, not just this batch."""
    out: dict[str, list[Signal]] = {}
    items = [(cid, f) for cid, fs in facts_by_claim.items() for f in fs]
    for i, (ca, fa) in enumerate(items):
        for cb, fb in items[i + 1:]:
            if ca == cb:
                continue
            d = reuse_distance(fa, fb) if fa.stored and fb.stored else hamming(fa.hash, fb.hash)
            if d > max_distance:
                continue
            (early, fe), (late, fl) = sorted([(ca, fa), (cb, fb)], key=lambda x: filed_on[x[0]])
            out.setdefault(late, []).append(Signal(
                "PHOTO_REUSED", "fraud",
                f"{fl.path.name} is the same photo as {fe.path.name} from earlier claim {early} (hash distance {d}/256)"))
            out.setdefault(early, []).append(Signal(
                "PHOTO_COPIED_LATER", "info", f"{fe.path.name} was reused on later claim {late}"))
    return out
