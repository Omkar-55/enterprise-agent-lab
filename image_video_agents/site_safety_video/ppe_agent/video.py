"""ffmpeg helpers: probe a clip and take one frame every N seconds at exact timestamps."""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


def _need(binary: str) -> str:
    path = shutil.which(binary)
    if not path:
        raise RuntimeError(f"{binary} not found. Install ffmpeg (brew install ffmpeg / apt install ffmpeg).")
    return path


@dataclass
class ClipMeta:
    path: Path
    duration_s: float
    fps: float
    width: int
    height: int


def probe(path: str | Path) -> ClipMeta:
    path = Path(path)
    out = subprocess.run([_need("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True)
    data = json.loads(out.stdout)
    s = data["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    return ClipMeta(path, float(data["format"]["duration"]), float(num) / float(den), int(s["width"]), int(s["height"]))


def sample_frames(meta: ClipMeta, every_s: float, out_dir: str | Path) -> list[tuple[float, Path]]:
    """Every `every_s` seconds, picked by frame number so each timestamp is exact (CCTV needs time coverage,
    so unlike a screen recording nothing is de-duplicated)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    step = max(1, round(every_s * meta.fps))
    subprocess.run([_need("ffmpeg"), "-y", "-loglevel", "error", "-i", str(meta.path), "-vf",
                    f"select=not(mod(n\\,{step}))", "-vsync", "vfr", str(out_dir / "t%04d.png")], check=True)
    frames = sorted(out_dir.glob("t*.png"))
    return [(round(i * step / meta.fps, 2), p) for i, p in enumerate(frames)]
