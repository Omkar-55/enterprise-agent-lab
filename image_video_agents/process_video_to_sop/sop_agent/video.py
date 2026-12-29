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


def sample_keyframes(video: str | Path, out_dir: str | Path, every_s: float = 1.0, max_frames: int = 60,
                     min_change: float = 0.4, width: int = 1280,
                     keep_before_change: bool = True, rescue_short: bool = True) -> list[tuple[float, Path]]:
    """Pick the frames worth sending to an image-only model.

    1. Grab one frame every `every_s` seconds (scaled to `width`).
    2. Drop frames that are near-identical to the last kept one (static screen = no new action),
       but keep the frame right before each change (cursor on the button about to be clicked).
    3. Add a frame for any screen shown between two samples (`rescue_short_screens`).
    4. If still over `max_frames`, keep an even spread, always keeping the first and last.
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
    if rescue_short:
        kept = rescue_short_screens(video, kept, out_dir, width=width)
    if len(kept) > max_frames:
        step = (len(kept) - 1) / (max_frames - 1)
        kept = [kept[round(i * step)] for i in range(max_frames)]
    return kept


def box_to_px(box_1000: list[int], w: int, h: int) -> tuple[int, int, int, int]:
    ymin, xmin, ymax, xmax = box_1000
    return int(xmin / 1000 * w), int(ymin / 1000 * h), int(xmax / 1000 * w), int(ymax / 1000 * h)


def px_to_box(px: tuple[int, int, int, int], w: int, h: int) -> list[int]:
    x0, y0, x1, y1 = px
    return [max(0, round(y0 / h * 1000)), max(0, round(x0 / w * 1000)),
            min(1000, round(y1 / h * 1000)), min(1000, round(x1 / w * 1000))]


def find_patch(source_png: str | Path, box_1000: list[int], target_png: str | Path,
               search_px: int = 240, max_diff: float = 14.0) -> list[int] | None:
    """Find where the region `box_1000` of `source_png` sits in `target_png`.

    Used to keep redacting PII after the page scrolls or the panel moves: the model flagged
    the account number once, and we look for the same pixels on later screens. Searches
    +-search_px around the old position at half resolution. Returns the new box, or None
    if nothing within `max_diff` (mean grey-level difference) is found.
    """
    import numpy as np

    src = Image.open(source_png).convert("L")
    tgt = Image.open(target_png).convert("L")
    if src.size != tgt.size:
        return None
    w, h = src.size
    x0, y0, x1, y1 = box_to_px(box_1000, w, h)
    s = 2  # half resolution keeps the search fast in pure numpy
    a = np.asarray(src.resize((w // s, h // s)), dtype=np.int16)
    b = np.asarray(tgt.resize((w // s, h // s)), dtype=np.int16)
    px0, py0, px1, py1 = x0 // s, y0 // s, max(x1 // s, x0 // s + 2), max(y1 // s, y0 // s + 2)
    patch = a[py0:py1, px0:px1]
    if patch.size == 0 or patch.std() < 3:  # blank patch: nothing to recognise
        return None
    ph, pw = patch.shape
    r = search_px // s
    best, best_xy = None, None
    for dy in range(-r, r + 1):
        ty = py0 + dy
        if ty < 0 or ty + ph > b.shape[0]:
            continue
        for dx in range(-r // 2, r // 2 + 1, 2):
            tx = px0 + dx
            if tx < 0 or tx + pw > b.shape[1]:
                continue
            d = np.abs(b[ty:ty + ph, tx:tx + pw] - patch).mean()
            if best is None or d < best:
                best, best_xy = d, (tx, ty)
    if best is None or best > max_diff:
        return None
    tx, ty = best_xy
    pad = 4
    return px_to_box((tx * s - pad, ty * s - pad, tx * s + (x1 - x0) + pad, ty * s + (y1 - y0) + pad), w, h)


def rescue_short_screens(video: str | Path, kept: list[tuple[float, Path]], out_dir: str | Path,
                         dense_fps: float = 4.0, screen_change: float = 4.0, min_screen_s: float = 0.4,
                         width: int = 1280) -> list[tuple[float, Path]]:
    """Add a frame for any screen shown too briefly for the 1-per-second sample to catch.

    A confirm dialog on screen for 0.6 s often falls between two samples. Scan the video at
    `dense_fps` and low resolution; wherever the picture changes by more than `screen_change`
    and then holds for at least `min_screen_s`, make sure a kept frame falls inside that span.
    """
    out_dir = Path(out_dir) / "dense"
    out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run([_need("ffmpeg"), "-y", "-loglevel", "error", "-i", str(video),
                    "-vf", f"fps={dense_fps},scale=320:-2", str(out_dir / "d_%05d.png")], check=True)
    dense = sorted(out_dir.glob("d_*.png"))
    if not dense:
        return kept
    step = 1 / dense_fps
    spans: list[list[float]] = [[0.0, step]]
    anchor = dense[0]
    for i, p in enumerate(dense[1:], 1):
        if frame_difference(anchor, p) >= screen_change:
            spans.append([i * step, (i + 1) * step])
            anchor = p
        else:
            spans[-1][1] = (i + 1) * step
    times = [t for t, _ in kept]
    added = list(kept)
    for s0, s1 in spans:
        if s1 - s0 < min_screen_s or any(s0 - 1e-6 <= t < s1 - 1e-6 for t in times):
            continue
        mid = round((s0 + s1) / 2, 2)
        png = grab_frame(video, mid, Path(out_dir).parent / f"r_{int(mid * 100):06d}.png")
        if width and Image.open(png).width > width:
            Image.open(png).resize((width, round(Image.open(png).height * width / Image.open(png).width))).save(png)
        added.append((mid, png))
    return sorted(added, key=lambda x: x[0])
