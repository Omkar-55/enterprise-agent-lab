"""Pixels only: thermal frames -> temperatures -> camera motion -> stitched map -> panels -> anomalies."""
from __future__ import annotations

import json
import shutil
import warnings
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


def _need(binary: str) -> str:
    p = shutil.which(binary)
    if not p:
        raise RuntimeError(f"{binary} not found. Install ffmpeg (brew install ffmpeg / apt install ffmpeg).")
    return p


def ironbow(n: int = 256) -> np.ndarray:
    stops = [(0, (0, 0, 10)), (0.2, (60, 0, 110)), (0.4, (170, 20, 110)), (0.6, (235, 90, 20)),
             (0.8, (255, 190, 30)), (1.0, (255, 255, 230))]
    out = np.zeros((n, 3), np.float32)
    for i in range(n):
        v = i / (n - 1)
        for (a, ca), (b, cb) in zip(stops, stops[1:]):
            if a <= v <= b:
                k = (v - a) / (b - a)
                out[i] = [ca[j] + (cb[j] - ca[j]) * k for j in range(3)]
                break
    return out


class PaletteDecoder:
    """RGB -> °C by nearest palette colour, via a 32-level-per-channel lookup table."""

    def __init__(self, t_min: float, t_max: float):
        pal = ironbow()
        q = (np.arange(32) * 8 + 4).astype(np.float32)
        grid = np.stack(np.meshgrid(q, q, q, indexing="ij"), -1).reshape(-1, 3)
        idx = np.empty(len(grid), np.int32)
        for s in range(0, len(grid), 4096):
            d = ((grid[s:s + 4096, None, :] - pal[None]) ** 2).sum(-1)
            idx[s:s + 4096] = d.argmin(1)
        self.lut = (t_min + idx / 255 * (t_max - t_min)).astype(np.float32).reshape(32, 32, 32)

    def __call__(self, rgb: np.ndarray) -> np.ndarray:
        q = rgb >> 3
        return self.lut[q[..., 0], q[..., 1], q[..., 2]]


@dataclass
class FlightMeta:
    path: Path
    duration_s: float
    fps: float
    width: int
    height: int


def probe(path: str | Path) -> FlightMeta:
    path = Path(path)
    out = subprocess.run([_need("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True)
    d = json.loads(out.stdout)
    s = d["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    return FlightMeta(path, float(d["format"]["duration"]), float(num) / float(den), int(s["width"]), int(s["height"]))


def frames(meta: FlightMeta):
    proc = subprocess.Popen([_need("ffmpeg"), "-loglevel", "error", "-i", str(meta.path), "-f", "rawvideo",
                             "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    size = meta.width * meta.height * 3
    while True:
        buf = proc.stdout.read(size)
        if len(buf) < size:
            break
        yield np.frombuffer(buf, np.uint8).reshape(meta.height, meta.width, 3)
    proc.wait()


def _glare_mask(t: np.ndarray, glare_c: float, grow: int = 4) -> np.ndarray:
    """Near-saturated blobs plus a ring around them (video compression smears their edge)."""
    m = t > glare_c
    if not m.any():
        return m
    g = m.copy()
    for dy in range(-grow, grow + 1):
        for dx in range(-grow, grow + 1):
            g |= np.roll(np.roll(m, dy, 0), dx, 1)
    return g


def _best_offset(pa: np.ndarray, pb: np.ndarray, lo: int, hi: int) -> int:
    """s minimising mean |pa[i] - pb[i - s]| over the overlap, ignoring NaN."""
    best, best_s = None, 0
    n = len(pa)
    for s in range(lo, hi + 1):
        a = pa[max(0, s):n + min(0, s)]
        b = pb[max(0, -s):n - max(0, s)]
        ok = ~(np.isnan(a) | np.isnan(b))
        if ok.sum() < n // 3:
            continue
        d = float(np.abs(a[ok] - b[ok]).mean())
        if best is None or d < best:
            best, best_s = d, s
    return best_s


def shift(a: np.ndarray, b: np.ndarray, near: tuple[int, int] | None = None, radius: int = 6,
          glare_c: float = 66.0, max_px: int = 30) -> tuple[int, int]:
    """How far the scene moved from frame b to frame a (dx, dy): a(x, y) ~ b(x - dx, y - dy).

    Matches column and row temperature profiles, leaving out sun glare. Glare sits still on screen, so
    anything that compares whole frames locks onto "no movement" while it is visible. With `near` (the last
    shift), only offsets within `radius` px of it are tried, because a drone can't change speed much in a
    tenth of a second and panel rows repeat every pitch.
    """
    a = np.where(_glare_mask(a, glare_c), np.nan, a)
    b = np.where(_glare_mask(b, glare_c), np.nan, b)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        lo_x, hi_x = (near[0] - radius, near[0] + radius) if near else (-max_px, max_px)
        dx = _best_offset(np.nanmean(a, axis=0), np.nanmean(b, axis=0), lo_x, hi_x)
        n = a.shape[1]   # rows: compare after removing the x shift so the panels line up
        a2 = a[:, max(0, dx):n + min(0, dx)]
        b2 = b[:, max(0, -dx):n - max(0, dx)]
        lo_y, hi_y = (near[1] - radius, near[1] + radius) if near else (-max_px, max_px)
        dy = _best_offset(np.nanmean(a2, axis=1), np.nanmean(b2, axis=1), lo_y, hi_y)
    return int(dx), int(dy)


@dataclass
class Mosaic:
    temp: np.ndarray            # °C, world coordinates at `scale`
    scale: int
    path: list[tuple[int, int]]
    first_frame: np.ndarray     # full-res RGB of frame 0, for the HUD read


def stitch(path: str | Path, rules: dict, scale: int = 2, stride: int = 2) -> Mosaic:
    """Stitch the flight into one temperature map. Each world pixel is the median of the frames that saw
    it, so glare that moves with the camera, and one-frame noise, drop out."""
    meta = probe(path)
    dec = PaletteDecoder(*rules["palette_range_c"])
    hud = rules["hud_height_px"]
    prev, pos, offsets, temps, first, last = None, (0, 0), [], [], None, None
    for i, rgb in enumerate(frames(meta)):
        if first is None:
            first = rgb.copy()
        t = dec(np.ascontiguousarray(rgb[hud:]))
        small = t[::scale, ::scale]
        if prev is not None:
            dx, dy = shift(small, prev, near=last)   # scene moves left as the drone flies right
            last = (dx, dy)
            pos = (pos[0] - dx, pos[1] - dy)
        prev = small
        if i % stride == 0:
            offsets.append(pos)
            temps.append(small.astype(np.float16))
    xs, ys = [p[0] for p in offsets], [p[1] for p in offsets]
    h, w = temps[0].shape
    W, Hh = max(xs) - min(xs) + w, max(ys) - min(ys) + h
    stack = np.full((len(temps), Hh, W), np.nan, np.float16)
    for k, ((x, y), t) in enumerate(zip(offsets, temps)):
        stack[k, y - min(ys):y - min(ys) + h, x - min(xs):x - min(xs) + w] = t
    world = np.empty((Hh, W), np.float32)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)   # corners no frame covered stay NaN
        for s in range(0, W, 256):   # strips keep memory down
            world[:, s:s + 256] = np.nanmedian(stack[:, :, s:s + 256].astype(np.float32), axis=0)
    return Mosaic(world, scale, offsets, first)


@dataclass
class Panel:
    pid: str
    box: tuple[int, int, int, int]   # x0, y0, x1, y1 in mosaic px
    median_c: float
    cells: np.ndarray                # cell medians, rows x cols


def _segments(mask: np.ndarray, min_len: int) -> list[tuple[int, int]]:
    out, start = [], None
    for i, on in enumerate(np.append(mask, False)):
        if on and start is None:
            start = i
        elif not on and start is not None:
            if i - start >= min_len:
                out.append((start, i))
            start = None
    return out


def find_panels(m: Mosaic, rules: dict) -> list[Panel]:
    t = np.nan_to_num(m.temp, nan=float(np.nanmedian(m.temp)))
    ground = float(np.percentile(t, 20))
    warm = t > ground + rules["panel_min_above_ground_c"]
    rows = _segments(warm.mean(axis=1) > 0.3, min_len=40 // m.scale)
    cx, cy = rules["cells"]
    panels = []
    for r, (y0, y1) in enumerate(rows):
        label = chr(ord("A") + r)
        cols = _segments(warm[y0:y1].mean(axis=0) > 0.5, min_len=60 // m.scale)
        for k, (x0, x1) in enumerate(cols, 1):
            inner = t[y0 + 2:y1 - 2, x0 + 2:x1 - 2]
            hh, ww = inner.shape
            cells = np.array([[np.median(inner[j * hh // cy:(j + 1) * hh // cy, i * ww // cx:(i + 1) * ww // cx])
                               for i in range(cx)] for j in range(cy)])
            panels.append(Panel(f"{label}{k:02d}", (x0, y0, x1, y1), float(np.median(inner)), cells))
    return panels


@dataclass
class Anomaly:
    pid: str
    kind: str          # hot_cell / bypass_diode / panel_offline / string_offline
    delta_c: float
    severity: str
    box: tuple[int, int, int, int]
    detail: str = ""
    model_kind: str | None = None
    status: str = "code only"
    notes: list[str] = field(default_factory=list)
    members: list[str] = field(default_factory=list)


def severity(dt: float, rules: dict) -> str:
    s = rules["severity_c"]
    return "urgent" if dt >= s["urgent"] else "high" if dt >= s["high"] else "medium"


def find_anomalies(panels: list[Panel], rules: dict) -> list[Anomaly]:
    th, win = rules["thresholds_c"], rules["neighbour_window"]
    out: list[Anomaly] = []
    by_row: dict[str, list[Panel]] = {}
    for p in panels:
        by_row.setdefault(p.pid[0], []).append(p)
    for row in by_row.values():
        meds = [p.median_c for p in row]
        offline = []
        for i, p in enumerate(row):
            nb = [meds[j] for j in range(max(0, i - win), min(len(row), i + win + 1)) if j != i]
            base = float(np.median(nb)) if nb else p.median_c
            d_panel = p.median_c - base
            cols = p.cells.mean(axis=0)
            thirds = [float(np.median(p.cells[:, k * 2:(k + 1) * 2])) for k in range(3)]
            hot = float(p.cells.max() - np.median(p.cells))
            if d_panel >= th["offline_panel"] and np.ptp(thirds) < th["diode_third"]:
                offline.append((i, p, d_panel))
                continue
            k = int(np.argmax(thirds))
            d_third = thirds[k] - float(np.median([thirds[j] for j in range(3) if j != k]))
            if d_third >= th["diode_third"]:
                out.append(Anomaly(p.pid, "bypass_diode", round(d_third, 1), severity(d_third, rules), p.box,
                                   f"third {k + 1} of 3 warm"))
            elif hot >= th["hot_cell"]:
                j, c = np.unravel_index(int(p.cells.argmax()), p.cells.shape)
                out.append(Anomaly(p.pid, "hot_cell", round(hot, 1), severity(hot, rules), p.box, f"cell row {j + 1}, col {c + 1}"))
            del cols
        # neighbouring offline panels are one string fault
        group: list = []
        for item in offline + [None]:
            if item and (not group or item[0] == group[-1][0] + 1):
                group.append(item)
                continue
            if group:
                ids = [g[1].pid for g in group]
                dt = round(float(np.mean([g[2] for g in group])), 1)
                x0 = min(g[1].box[0] for g in group); y0 = min(g[1].box[1] for g in group)
                x1 = max(g[1].box[2] for g in group); y1 = max(g[1].box[3] for g in group)
                kind = "string_offline" if len(group) > 1 else "panel_offline"
                out.append(Anomaly(ids[0], kind, dt, severity(dt, rules), (x0, y0, x1, y1),
                                   f"{len(group)} panel(s) uniformly warm", members=ids))
            group = [item] if item else []
    return out
