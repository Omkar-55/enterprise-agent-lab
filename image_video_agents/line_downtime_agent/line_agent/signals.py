"""Per-frame signals read straight from pixels with ffmpeg + numpy (no model): where cartons are on the
belt, how fast the belt moves, and which stack-light lamp is on."""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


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
    d = json.loads(out.stdout)
    s = d["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    return ClipMeta(path, float(d["format"]["duration"]), float(num) / float(den), int(s["width"]), int(s["height"]))


def frames(meta: ClipMeta):
    """Yield every frame as an HxWx3 uint8 array."""
    proc = subprocess.Popen([_need("ffmpeg"), "-loglevel", "error", "-i", str(meta.path), "-f", "rawvideo",
                             "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    size = meta.width * meta.height * 3
    while True:
        buf = proc.stdout.read(size)
        if len(buf) < size:
            break
        yield np.frombuffer(buf, np.uint8).reshape(meta.height, meta.width, 3)
    proc.wait()


@dataclass
class FrameSignal:
    t: float
    cartons: list[float]          # carton centres (x px) along the scan band
    belt_px_per_frame: float      # measured belt shift since the previous frame
    lamp: str                     # red / amber / green / off


@dataclass
class ClipSignals:
    meta: ClipMeta
    frames: list[FrameSignal] = field(default_factory=list)


def carton_mask(rgb: np.ndarray, spec: dict) -> np.ndarray:
    r, g, b = (rgb[..., i].astype(np.float32) for i in range(3))
    return (r >= spec["min_r"]) & (r >= spec["r_over_b"] * (b + 1)) & (r >= spec["r_over_g"] * g)


def carton_centres(rgb: np.ndarray, rules: dict, min_len: int = 30) -> list[float]:
    cam = rules["camera"]
    y0, y1 = cam["scan_band_y"]
    col = carton_mask(rgb[y0:y1], rules["carton_colour"]).mean(axis=0) > 0.5
    centres, start = [], None
    for x, on in enumerate(np.append(col, False)):
        if on and start is None:
            start = x
        elif not on and start is not None:
            if x - start >= min_len:
                centres.append((start + x - 1) / 2)
            start = None
    return centres


def belt_profile(rgb: np.ndarray, rules: dict) -> np.ndarray:
    y0, y1 = rules["camera"]["belt_band_y"]
    return rgb[y0:y1].astype(np.float32).mean(axis=(0, 2))


def belt_shift(prev: np.ndarray, cur: np.ndarray, max_shift: int = 19) -> float:
    """Pixels the belt's stripes moved right between two frames (0 if stopped)."""
    best, best_s = None, 0
    n = len(cur)
    for s in range(0, max_shift + 1):
        d = float(np.abs(cur[s:] - prev[:n - s]).mean())
        if best is None or d < best - 0.05:
            best, best_s = d, s
    return float(best_s)


def lamp_state(rgb: np.ndarray, rules: dict) -> str:
    cam = rules["camera"]
    lit = {}
    for name, (x0, y0, x1, y1) in cam["lamps"].items():
        lit[name] = float(rgb[y0:y1, x0:x1].max(axis=2).mean())
    name, v = max(lit.items(), key=lambda kv: kv[1])
    return name if v >= cam["lamp_on_min"] else "off"


def read_clip(path: str | Path, rules: dict) -> ClipSignals:
    meta = probe(path)
    out = ClipSignals(meta)
    prev = None
    for i, rgb in enumerate(frames(meta)):
        prof = belt_profile(rgb, rules)
        shift = belt_shift(prev, prof) if prev is not None else 0.0
        out.frames.append(FrameSignal(round(i / meta.fps, 2), carton_centres(rgb, rules), shift, lamp_state(rgb, rules)))
        prev = prof
    return out


def grab_frame(video: str | Path, t: float, out_png: str | Path) -> Path:
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([_need("ffmpeg"), "-y", "-loglevel", "error", "-ss", f"{max(t, 0):.2f}", "-i", str(video),
                    "-frames:v", "1", str(out_png)], check=True)
    return out_png
