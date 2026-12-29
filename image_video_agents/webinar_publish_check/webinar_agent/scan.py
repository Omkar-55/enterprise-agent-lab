"""Pixels only: sample the recording, split it into slides, find pop-ups over the shared screen, and spot a
coloured classification band on a slide."""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image


def _need(b: str) -> str:
    p = shutil.which(b)
    if not p:
        raise RuntimeError(f"{b} not found. Install ffmpeg (brew install ffmpeg / apt install ffmpeg).")
    return p


def probe(path: str | Path) -> tuple[float, int, int]:
    out = subprocess.run([_need("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:format=duration", "-of", "json", str(path)], capture_output=True, text=True, check=True)
    d = json.loads(out.stdout)
    return float(d["format"]["duration"]), int(d["streams"][0]["width"]), int(d["streams"][0]["height"])


def sampled(path: str | Path, fps: float):
    dur, w, h = probe(path)
    proc = subprocess.Popen([_need("ffmpeg"), "-loglevel", "error", "-i", str(path), "-vf", f"fps={fps}", "-f", "rawvideo",
                             "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    i = 0
    while True:
        buf = proc.stdout.read(w * h * 3)
        if len(buf) < w * h * 3:
            break
        yield i / fps, np.frombuffer(buf, np.uint8).reshape(h, w, 3)
        i += 1
    proc.wait()


def _grey(a: np.ndarray, size=(160, 90)) -> np.ndarray:
    """Small colour signature. Colour, not grey: two section slides in blue and purple are the same grey."""
    return np.asarray(Image.fromarray(a).resize(size), dtype=np.float32)


def dhash(a: np.ndarray) -> int:
    g = np.asarray(Image.fromarray(a).convert("L").resize((17, 16)), dtype=np.int16)
    bits = (g[:, 1:] > g[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def red_band(screen: np.ndarray, min_width: float = 0.6) -> bool:
    """A saturated red bar across most of the slide: the usual look of a classification band."""
    r, g, b = (screen[..., i].astype(np.int16) for i in range(3))
    red = (r > 170) & (g < 90) & (b < 90)
    rows = red.mean(axis=1) >= min_width
    return int(rows.sum()) >= 8


@dataclass
class Scene:
    start: float
    end: float
    frame: np.ndarray                 # the last clean frame of the screen (all builds shown)
    hash: int
    band: bool
    slide_id: int = -1


@dataclass
class Overlay:
    start: float
    end: float
    frame: np.ndarray                 # full screen while the pop-up is visible


@dataclass
class ScanResult:
    duration: float
    scenes: list[Scene] = field(default_factory=list)
    overlays: list[Overlay] = field(default_factory=list)
    slides: list[Scene] = field(default_factory=list)   # one per unique slide, first appearance


def scan(path: str | Path, rules: dict) -> ScanResult:
    x0, y0, x1, y1 = rules["screen"]
    ox0, oy0, ox1, oy1 = rules["overlay_zone"]
    zx0, zy0, zx1, zy1 = ox0 - x0, oy0 - y0, ox1 - x0, oy1 - y0
    tb = rules["title_band_px"]
    dur, _, _ = probe(path)
    res = ScanResult(dur)
    step = 1 / rules["sample_fps"]
    anchor = None              # grey signature of the current scene, overlay zone masked
    anchor_title = None
    zone_ref = None            # the overlay zone as it looks with no pop-up
    cur: Scene | None = None
    ov_start, ov_frame = None, None
    for t, rgb in sampled(path, rules["sample_fps"]):
        screen = rgb[y0:y1, x0:x1]
        masked = screen.copy()
        masked[zy0:zy1, zx0:zx1] = 0
        sig = _grey(masked)
        title = _grey(screen[:tb], (160, 18))
        zone = _grey(screen[zy0:zy1, zx0:zx1], (64, 18))
        # A new slide changes the title band, or most of the screen. A build (a bullet appearing) does neither.
        # White slide to white slide changes little overall, so the title band alone is enough.
        new_scene = cur is None or float(np.abs(title - anchor_title).mean()) >= rules["title_change"] \
            or float(np.abs(sig - anchor).mean()) >= rules["scene_change"]
        if new_scene:
            if cur:
                cur.end = t
                res.scenes.append(cur)
            if ov_start is not None:
                res.overlays.append(Overlay(ov_start, t, ov_frame))
                ov_start = None
            cur = Scene(t, t + step, screen.copy(), dhash(screen), red_band(screen))
            zone_ref = zone
        else:
            # a build (a bullet appearing) updates the scene's picture but is the same slide
            if float(np.abs(zone - zone_ref).mean()) < rules["overlay_change"]:
                cur.frame = screen.copy()
                cur.hash = dhash(screen)
                cur.band = cur.band or red_band(screen)
        anchor, anchor_title = sig, title
        popped = float(np.abs(zone - zone_ref).mean()) >= rules["overlay_change"]
        if popped and ov_start is None:
            ov_start, ov_frame = t, screen.copy()
        elif not popped and ov_start is not None:
            res.overlays.append(Overlay(ov_start, t, ov_frame))
            ov_start = None
    if cur:
        cur.end = dur
        res.scenes.append(cur)
    if ov_start is not None:
        res.overlays.append(Overlay(ov_start, dur, ov_frame))
    res.overlays = [o for o in res.overlays if o.end - o.start >= rules["min_overlay_s"]]
    for sc in res.scenes:
        # the same slide shown again: near-identical hash AND near-identical picture (flat section slides
        # in different colours share a hash)
        match = next((s for s in res.slides if hamming(s.hash, sc.hash) <= 12
                      and float(np.abs(_grey(s.frame) - _grey(sc.frame)).mean()) < 4), None)
        if match:
            sc.slide_id = match.slide_id
        else:
            sc.slide_id = len(res.slides)
            res.slides.append(sc)
    return res
