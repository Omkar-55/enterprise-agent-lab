"""Render synthetic thermal drone flights over a solar block, plus their ground truth.

The drone flies along two rows of panels (A and B) at a fixed height. The picture is a thermal image in
an "ironbow" palette from 15 to 75 °C, with a HUD showing irradiance, wind and height. Each flight
scripts panel faults: a hot cell, a failed bypass diode (a third of the panel warm), a panel or string
offline (whole panels warm), plus things that are not faults: sun glare that moves with the camera,
and a cloud shadow. Everything is drawn here; no real site.

    python scripts/make_sample_flights.py      # writes samples/flights/*.mp4 and samples/ground_truth.json
"""
from __future__ import annotations

import json
import math
import random
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H, FPS = 960, 540, 10
T_MIN, T_MAX = 15.0, 75.0
PANEL_W, PANEL_H, GAP = 120, 200, 20      # px in world coordinates
PITCH = PANEL_W + GAP
ROWS = {"A": 90, "B": 320}                  # world y of each row's top edge
X0 = 200                                     # world x of the first panel
CELLS_X, CELLS_Y = 6, 10
HUD_H = 40


def ironbow(n: int = 256) -> np.ndarray:
    """Black → purple → red → orange → yellow → white, the usual thermal palette."""
    stops = [(0, (0, 0, 10)), (0.2, (60, 0, 110)), (0.4, (170, 20, 110)), (0.6, (235, 90, 20)),
             (0.8, (255, 190, 30)), (1.0, (255, 255, 230))]
    out = np.zeros((n, 3), np.uint8)
    for i in range(n):
        v = i / (n - 1)
        for (a, ca), (b, cb) in zip(stops, stops[1:]):
            if a <= v <= b:
                k = (v - a) / (b - a)
                out[i] = [round(ca[j] + (cb[j] - ca[j]) * k) for j in range(3)]
                break
    return out


PALETTE = ironbow()


def font(size, bold=False):
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/System/Library/Fonts/Supplemental/Arial.ttf", "C:/Windows/Fonts/arial.ttf"]:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


@dataclass
class Flight:
    name: str
    panels: int = 36                         # per row
    faults: list[dict] = field(default_factory=list)   # {"panel": "A07", "type": hot_cell|diode|offline, "dt": °C}
    irradiance: int = 820
    speed: float = 220.0                     # px/s
    speed_jitter: float = 0.0                # fraction
    wobble_px: float = 0.0                   # vertical sway amplitude
    glare: tuple | None = None               # (t0, t1, screen x, screen y, radius)
    cloud: tuple | None = None               # (world x0, world x1, °C cooler)
    seed: int = 3
    ambient_panel: float = 38.0


def world_temperature(f: Flight) -> np.ndarray:
    rng = random.Random(f.seed)
    ww = X0 + f.panels * PITCH + 400
    t = np.full((H + 160, ww), 22.0, np.float32)
    t += np.random.default_rng(f.seed).normal(0, 0.4, t.shape).astype(np.float32)  # ground texture
    faults = {x["panel"]: x for x in f.faults}
    for row, y in ROWS.items():
        for k in range(f.panels):
            pid = f"{row}{k + 1:02d}"
            x = X0 + k * PITCH
            base = f.ambient_panel + rng.uniform(-0.8, 0.8)
            panel = np.full((PANEL_H, PANEL_W), base, np.float32)
            cw, ch = PANEL_W // CELLS_X, PANEL_H // CELLS_Y
            for cy in range(CELLS_Y):
                for cx in range(CELLS_X):
                    panel[cy * ch:(cy + 1) * ch, cx * cw:(cx + 1) * cw] += rng.uniform(-0.4, 0.4)
            fl = faults.get(pid)
            if fl:
                if fl["type"] == "hot_cell":
                    cx, cy = fl.get("cell", (2, 4))
                    panel[cy * ch:(cy + 1) * ch, cx * cw:(cx + 1) * cw] += fl["dt"]
                elif fl["type"] == "diode":
                    third = fl.get("third", 1)
                    panel[:, third * 2 * cw:(third + 1) * 2 * cw] += fl["dt"]
                elif fl["type"] == "offline":
                    panel += fl["dt"]
            panel[:2, :] -= 3; panel[-2:, :] -= 3; panel[:, :2] -= 3; panel[:, -2:] -= 3   # frame
            t[y:y + PANEL_H, x:x + PANEL_W] = panel
    if f.cloud:
        a, b, cool = f.cloud
        t[:, a:b] -= cool
    return t


def to_rgb(temp: np.ndarray) -> np.ndarray:
    idx = np.clip((temp - T_MIN) / (T_MAX - T_MIN) * 255, 0, 255).astype(np.uint8)
    return PALETTE[idx]


def camera_path(f: Flight, seconds: float) -> list[tuple[float, float]]:
    rng = random.Random(f.seed + 1)
    x, out = 0.0, []
    for i in range(int(seconds * FPS)):
        t = i / FPS
        v = f.speed * (1 + f.speed_jitter * math.sin(t * 1.3 + rng.random()))
        out.append((x, 80 + f.wobble_px * math.sin(t * 2.1)))
        x += v / FPS
    return out


def duration(f: Flight) -> float:
    return (X0 + f.panels * PITCH + 200 - W) / f.speed


def render(f: Flight, out: Path) -> dict:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required")
    temp = world_temperature(f)
    rgb_world = to_rgb(temp)
    path = camera_path(f, duration(f))
    out.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                             "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", str(out)],
                            stdin=subprocess.PIPE)
    fh, fb = font(15), font(15, True)
    for i, (cx, cy) in enumerate(path):
        t = i / FPS
        x0, y0 = int(round(cx)), int(round(cy))
        frame = rgb_world[y0:y0 + H - HUD_H, x0:x0 + W].copy()
        if f.glare and f.glare[0] <= t < f.glare[1]:
            gx, gy, r = f.glare[2:]
            yy, xx = np.ogrid[:frame.shape[0], :W]
            m = (xx - gx) ** 2 + (yy - gy) ** 2 <= r * r
            frame[m] = PALETTE[250]
        img = Image.new("RGB", (W, H), (10, 10, 14))
        img.paste(Image.fromarray(frame), (0, HUD_H))
        d = ImageDraw.Draw(img)
        d.text((12, 11), f"BLOCK 4  ·  {f.name}", font=fb, fill=(230, 230, 230))
        d.text((230, 11), f"Irradiance {f.irradiance} W/m²   Wind 3 m/s   Height 30 m   t {t:4.1f}s", font=fh, fill=(200, 200, 200))
        for k in range(160):   # scale bar
            d.line([(780 + k, 10), (780 + k, 28)], fill=tuple(int(v) for v in PALETTE[int(k / 159 * 255)]))
        d.text((750, 11), f"{T_MIN:.0f}", font=fh, fill=(200, 200, 200))
        d.text((944, 11), f"{T_MAX:.0f}", font=font(11), fill=(200, 200, 200))
        proc.stdin.write(img.tobytes())
    proc.stdin.close()
    proc.wait()
    return truth(f)


def truth(f: Flight) -> dict:
    return {"panels_per_row": f.panels, "irradiance": f.irradiance,
            "faults": [{"panel": x["panel"], "type": x["type"], "dt": x["dt"]} for x in f.faults]}


SAMPLES = [
    Flight("flight_01", faults=[{"panel": "A07", "type": "hot_cell", "dt": 22, "cell": (3, 2)},
                                {"panel": "B15", "type": "diode", "dt": 9, "third": 2},
                                {"panel": "A24", "type": "offline", "dt": 6}, {"panel": "A25", "type": "offline", "dt": 6}],
           glare=(4.0, 9.0, 620, 200, 26)),
    Flight("flight_02", seed=7, faults=[{"panel": "B03", "type": "hot_cell", "dt": 12, "cell": (1, 7)},
                                        {"panel": "A30", "type": "diode", "dt": 10, "third": 0}],
           speed_jitter=0.2, wobble_px=12, cloud=(2600, 3400, 5)),
    Flight("flight_03", seed=11, panels=20, irradiance=520,
           faults=[{"panel": "A12", "type": "hot_cell", "dt": 15, "cell": (4, 5)}]),
]


def main() -> int:
    gt = {}
    for f in SAMPLES:
        gt[f.name] = render(f, ROOT / "samples" / "flights" / f"{f.name}.mp4")
        print(f.name, [x["panel"] + ":" + x["type"] for x in gt[f.name]["faults"]], f"{duration(f):.1f}s")
    (ROOT / "samples" / "ground_truth.json").write_text(json.dumps(gt, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
