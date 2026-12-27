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
