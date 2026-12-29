"""ffmpeg helpers: probe a video and grab frames. No OpenCV needed."""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageFilter


class FFmpegMissing(RuntimeError):
    pass


def _need(binary: str) -> str:
    path = shutil.which(binary)
    if not path:
        raise FFmpegMissing(f"{binary} not found. Install ffmpeg (brew install ffmpeg / apt install ffmpeg).")
    return path


@dataclass
class VideoMeta:
    path: Path
    duration_s: float
    width: int
    height: int
    size_mb: float


def probe(path: str | Path) -> VideoMeta:
    path = Path(path)
    out = subprocess.run(
        [_need("ffprobe"), "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height:format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(out.stdout)
    stream = data["streams"][0]
    return VideoMeta(
        path=path,
        duration_s=float(data["format"]["duration"]),
        width=int(stream["width"]),
        height=int(stream["height"]),
        size_mb=path.stat().st_size / 1e6,
    )


def grab_frame(video: str | Path, at_seconds: float, out_png: str | Path) -> Path:
    """Save the frame at `at_seconds` (clamped by caller) as PNG."""
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [_need("ffmpeg"), "-y", "-loglevel", "error", "-ss", f"{max(at_seconds, 0):.2f}",
         "-i", str(video), "-frames:v", "1", str(out_png)],
        check=True,
    )
    if not out_png.exists():
        raise RuntimeError(f"ffmpeg produced no frame at {at_seconds}s")
    return out_png


def _lum(v: int) -> float:
    c = v / 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def text_contrast(png: str | Path, box_1000: list[int]) -> float:
    """WCAG contrast ratio between the text and its background inside a box: the lightest and darkest 2% of
    pixels stand for the two, so anti-aliased edges don't drag the figure down."""
    img = Image.open(png).convert("RGB")
    w, h = img.size
    ymin, xmin, ymax, xmax = box_1000
    crop = img.crop((int(xmin / 1000 * w), int(ymin / 1000 * h), int(xmax / 1000 * w), int(ymax / 1000 * h)))
    raw = crop.tobytes()
    lum = sorted(0.2126 * _lum(raw[i]) + 0.7152 * _lum(raw[i + 1]) + 0.0722 * _lum(raw[i + 2])
                 for i in range(0, len(raw), 3))
    if not lum:
        return 21.0
    k = max(1, len(lum) // 50)
    dark, light = sum(lum[:k]) / k, sum(lum[-k:]) / k
    return round((light + 0.05) / (dark + 0.05), 2)


def ink_height_pct(png: str | Path, box_1000: list[int]) -> float:
    """Height of the printed text inside a box, as % of the frame height: rows whose pixels span a clear range of
    brightness carry ink. A cross-check on the model's line_height."""
    img = Image.open(png).convert("L")
    w, h = img.size
    ymin, xmin, ymax, xmax = box_1000
    crop = img.crop((int(xmin / 1000 * w), int(ymin / 1000 * h), int(xmax / 1000 * w), max(int(ymin / 1000 * h) + 1,
                                                                                         int(ymax / 1000 * h))))
    rows = [crop.crop((0, y, crop.width, y + 1)).getextrema() for y in range(crop.height)]
    ink = [y for y, (lo, hi) in enumerate(rows) if hi - lo > 60]
    return round((ink[-1] - ink[0] + 1) / h * 100, 2) if ink else 0.0


def blur_box(png: str | Path, box_1000: list[int], radius: int = 18) -> None:
    """Blur a [ymin, xmin, ymax, xmax] region given on a 0-1000 grid, in place."""
    img = Image.open(png).convert("RGB")
    w, h = img.size
    ymin, xmin, ymax, xmax = box_1000
    region = (int(xmin / 1000 * w), int(ymin / 1000 * h), int(xmax / 1000 * w), int(ymax / 1000 * h))
    patch = img.crop(region).filter(ImageFilter.GaussianBlur(radius))
    img.paste(patch, region[:2])
    img.save(png)


def frame_difference(a: str | Path, b: str | Path) -> float:
    """Mean absolute pixel difference (0-255) between two frames at 160px wide."""
    ia = Image.open(a).convert("L").resize((160, 90))
    ib = Image.open(b).convert("L").resize((160, 90))
    pa, pb = ia.tobytes(), ib.tobytes()
    return sum(abs(x - y) for x, y in zip(pa, pb)) / len(pa)


def shrink_video(src: str | Path, dst: str | Path, height: int = 720, fps: int = 2, crf: int = 32) -> Path:
    """Re-encode for upload: 720p, 2 fps, no audio. Screen recordings barely change
    between frames, so this keeps UI text readable at a fraction of the size."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [_need("ffmpeg"), "-y", "-loglevel", "error", "-i", str(src), "-an",
         "-vf", f"scale=-2:'min({height},ih)',fps={fps}", "-c:v", "libx264", "-crf", str(crf),
         "-preset", "veryfast", "-pix_fmt", "yuv420p", str(dst)],
        check=True,
    )
    return dst


def sample_keyframes(video: str | Path, out_dir: str | Path, every_s: float = 1.0, max_frames: int = 60,
                     min_change: float = 0.4, width: int = 1280,
                     keep_before_change: bool = True) -> list[tuple[float, Path]]:
    """Pick the frames worth sending to an image-only model.

    1. Grab one frame every `every_s` seconds (scaled to `width`).
    2. Drop frames that are near-identical to the last kept one (static screen = no new action),
       but keep the frame right before each change (cursor on the button about to be clicked).
    3. If still over `max_frames`, keep an even spread, always keeping the first and last.
    Returns [(seconds, png_path)] in time order.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [_need("ffmpeg"), "-y", "-loglevel", "error", "-i", str(video),
         "-vf", f"fps=1/{every_s},scale='min({width},iw)':-2", str(out_dir / "f_%05d.png")],
        check=True,
    )
    frames = sorted(out_dir.glob("f_*.png"))
    timed = [((int(p.stem[2:]) - 1) * every_s, p) for p in frames]
    kept: list[tuple[float, Path]] = []
    prev: tuple[float, Path] | None = None
    for t, p in timed:
        if not kept or frame_difference(kept[-1][1], p) >= min_change:
            # Also keep the frame just before a change: it shows where the cursor was
            # when the user clicked, which is how the model tells which button it was.
            if keep_before_change and prev and kept and prev[1] != kept[-1][1]:
                kept.append(prev)
            kept.append((t, p))
        prev = (t, p)
    if timed and kept[-1][1] != timed[-1][1]:
        kept.append(timed[-1])  # the end state is always useful
    if len(kept) > max_frames:
        step = (len(kept) - 1) / (max_frames - 1)
        kept = [kept[round(i * step)] for i in range(max_frames)]
    return kept
