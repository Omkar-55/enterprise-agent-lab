"""Free, deterministic photo checks: reuse across claims, capture date vs incident, editing, quality.

None of these needs a model, and each one is explainable to a claims handler and an auditor.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageStat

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
    return PhotoFacts(path, img.width, img.height, taken, str(exif.get(0x0131, "") or ""),
                      round(ImageStat.Stat(grey).mean[0], 1), round(light / heavy if heavy else 0, 3), dhash(path))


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
               max_distance: int = 20) -> dict[str, list[Signal]]:
    """Near-duplicate photos submitted on different claims. The later claim gets a fraud signal; the
    earlier one only an info note, since its customer may be the victim of the copy. In production
    the index holds the insurer's photo history, not just this batch."""
    out: dict[str, list[Signal]] = {}
    items = [(cid, f) for cid, fs in facts_by_claim.items() for f in fs]
    for i, (ca, fa) in enumerate(items):
        for cb, fb in items[i + 1:]:
            if ca == cb or hamming(fa.hash, fb.hash) > max_distance:
                continue
            d = hamming(fa.hash, fb.hash)
            (early, fe), (late, fl) = sorted([(ca, fa), (cb, fb)], key=lambda x: filed_on[x[0]])
            out.setdefault(late, []).append(Signal(
                "PHOTO_REUSED", "fraud",
                f"{fl.path.name} is the same photo as {fe.path.name} from earlier claim {early} (hash distance {d}/256)"))
            out.setdefault(early, []).append(Signal(
                "PHOTO_COPIED_LATER", "info", f"{fe.path.name} was reused on later claim {late}"))
    return out
