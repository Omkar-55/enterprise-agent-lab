"""Free, deterministic fixes for the most common rejections.

- background: flood-fill the backdrop from the corners and paint it white
  (works on flat studio backdrops; real photos need a segmentation model)
- framing: crop to the product, pad to a square with an even margin
- size: resize to the channel's working size, save as optimised JPEG
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from .image_checks import ImageMetrics

TARGET_PX = 2000


def whiten_background(img: Image.Image, tolerance: int = 40) -> Image.Image:
    img = img.convert("RGB").copy()
    w, h = img.size
    for corner in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]:
        if img.getpixel(corner) != (255, 255, 255):
            ImageDraw.floodfill(img, corner, (255, 255, 255), thresh=tolerance)
    return img


def reframe(img: Image.Image, bbox: tuple[int, int, int, int] | None, target_fill: float = 0.85,
            out_px: int = TARGET_PX) -> Image.Image:
    if bbox:
        img = img.crop(bbox)
    side = int(max(img.size) / target_fill)
    canvas = Image.new("RGB", (side, side), (255, 255, 255))
    canvas.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
    return canvas.resize((out_px, out_px), Image.LANCZOS)


def remediate(src: str | Path, dst: str | Path, metrics: ImageMetrics, codes: set[str]) -> Path:
    from .image_checks import measure

    img = Image.open(src).convert("RGB")
    bbox = metrics.product_bbox
    if "BACKGROUND_NOT_WHITE" in codes:
        img = whiten_background(img)
        tmp = Path(dst).with_suffix(".tmp.png")
        img.save(tmp)
        bbox = measure(tmp).product_bbox  # re-measure after the backdrop is gone
        tmp.unlink()
    img = reframe(img, bbox)
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    img.save(dst, "JPEG", quality=90, optimize=True)
    return dst
