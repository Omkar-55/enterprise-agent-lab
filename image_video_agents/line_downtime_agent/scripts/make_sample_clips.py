"""Render synthetic camera clips of a packing line (fictional "Line 3"), plus their ground truth.

A carton conveyor runs left to right past a photo-eye. A stack light and an HMI panel show the line's
state. Each clip scripts events: a jam at the guide rail, the infeed running empty, a motor fault, a
planned changeover, a slow belt. Everything is drawn here; no real plant, brand or person.

    python scripts/make_sample_clips.py            # writes samples/clips/*.mp4 and samples/ground_truth.json
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H, FPS = 960, 540, 10
BELT_Y0, BELT_Y1 = 262, 362
CARTON = 70
GATE_X = 600          # photo-eye position; a unit counts when a carton's centre passes it
SPEED = 80.0          # px/s at rated speed
IDEAL_CYCLE = 3.0     # s between cartons at rated speed
CARTON_RGB = (176, 124, 72)


def font(size, bold=False):
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/System/Library/Fonts/Supplemental/Arial.ttf", "C:/Windows/Fonts/arial.ttf"]:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


F, FB, FH = font(18), font(18, True), font(24, True)


@dataclass
class Carton:
    x: float
    stuck: bool = False
    counted: bool = False


@dataclass
class Scenario:
    """events: list of {"type": jam|starved|fault|changeover|pause|slow, "start", "end", ...}"""
    name: str
    seconds: int = 60
    events: list[dict] = field(default_factory=list)
    lighting: float = 1.0          # 1.0 normal, <1 dimmer camera
    walker: tuple[float, float] | None = None  # a person crosses in front of the gate between these times
    lamp_dead: bool = False        # stack light not working
    carton_rgb: tuple = CARTON_RGB  # carton colour (a new SKU may ship in white boxes)


def active(sc: Scenario, t: float, kind: str):
    return next((e for e in sc.events if e["type"] == kind and e["start"] <= t < e["end"]), None)


def simulate(sc: Scenario):
    """Yields (t, state) at FPS. state carries cartons, belt phase and HMI/lamp state."""
    dt = 1 / FPS
    cartons = [Carton(x) for x in (GATE_X - 75 - 240 * k for k in range(3)) if x > -CARTON]
    phase, next_spawn = 0.0, 1.0
    units: list[float] = []
    for i in range(sc.seconds * FPS):
        t = i * dt
        fault, change, pause = active(sc, t, "fault"), active(sc, t, "changeover"), active(sc, t, "pause")
        jam, starved, slow = active(sc, t, "jam"), active(sc, t, "starved"), active(sc, t, "slow")
        running = not (fault or change or pause)
        speed = SPEED * (slow["factor"] if slow else 1.0)
        if running:
            phase += speed * dt
            cartons.sort(key=lambda c: -c.x)
            ahead = None
            for c in cartons:
                if not c.stuck:
                    nx = c.x + speed * dt
                    if ahead is not None:
                        nx = min(nx, ahead.x - CARTON - 4)
                    if jam and not any(o.stuck for o in cartons) and c.x < 500 <= nx:
                        nx, c.stuck = 500, True
                    c.x = max(c.x, nx)
                ahead = c
            for c in cartons:
                if not c.counted and c.x + CARTON / 2 >= GATE_X:
                    c.counted = True
                    units.append(round(t, 1))
            cartons = [c for c in cartons if c.x < W]
            cycle = IDEAL_CYCLE / (slow["factor"] if slow else 1.0)
            if t >= next_spawn:
                if not starved and not any(c.x < 10 for c in cartons):
                    cartons.append(Carton(-CARTON))
                next_spawn += cycle
        else:
            next_spawn += dt  # upstream waits too
        if not jam:
            for c in cartons:
                if c.stuck:
                    c.stuck = False
                    c.x = W + 1  # operator lifts the jammed carton off the line
            cartons = [c for c in cartons if c.x < W]
        if fault:
            lamp, hmi = "red", f"FAULT {fault.get('code', 'E-114')}  {fault.get('text', 'MOTOR OVERLOAD')}"
        elif change:
            lamp, hmi = "amber", "CHANGEOVER  SKU 4471 > 4480"
        elif pause:
            lamp, hmi = "green", "RUNNING"
        else:
            lamp, hmi = "green", "RUNNING"
        if sc.lamp_dead:
            lamp = "off"
        yield t, {"cartons": list(cartons), "phase": phase, "lamp": lamp, "hmi": hmi, "units": len(units),
                  "running": running}
    sc.units = units  # type: ignore[attr-defined]


LAMPS = {"red": (0, (230, 40, 40)), "amber": (1, (245, 170, 20)), "green": (2, (40, 200, 70))}


def draw(sc: Scenario, t: float, st: dict) -> Image.Image:
    img = Image.new("RGB", (W, H), (120, 124, 128))
    d = ImageDraw.Draw(img)
    for gx in range(0, W, 80):  # floor tiles
        d.line([(gx, 380), (gx - 60, H)], fill=(110, 114, 118), width=2)
    d.rectangle([0, BELT_Y0 - 8, W, BELT_Y0], fill=(70, 74, 80))       # rails
    d.rectangle([0, BELT_Y1, W, BELT_Y1 + 8], fill=(70, 74, 80))
    d.rectangle([0, BELT_Y0, W, BELT_Y1], fill=(40, 42, 46))            # belt
    off = int(st["phase"]) % 40
    for sx in range(-40 + off, W + 40, 40):
        d.polygon([(sx, BELT_Y1), (sx + 14, BELT_Y1), (sx + 34, BELT_Y0), (sx + 20, BELT_Y0)], fill=(62, 64, 70))
    d.rectangle([GATE_X - 6, 200, GATE_X + 6, BELT_Y0 - 8], fill=(30, 30, 30))   # photo-eye post
    d.rectangle([GATE_X - 6, BELT_Y1 + 8, GATE_X + 6, 420], fill=(30, 30, 30))
    for c in st["cartons"]:
        y0 = BELT_Y0 + 12
        if c.stuck:
            cx, cy = c.x + CARTON / 2, y0 + CARTON / 2
            pts = [(cx - 44, cy - 10), (cx + 6, cy - 44), (cx + 44, cy + 10), (cx - 6, cy + 44)]
            d.polygon(pts, fill=sc.carton_rgb, outline=(110, 70, 30))
        else:
            d.rectangle([c.x, y0, c.x + CARTON, y0 + CARTON], fill=sc.carton_rgb, outline=(110, 70, 30), width=2)
            d.line([(c.x, y0 + CARTON / 2), (c.x + CARTON, y0 + CARTON / 2)], fill=(200, 170, 120), width=4)
    # stack light
    d.rectangle([872, 40, 878, 200], fill=(40, 40, 40))
    for name, (k, rgb) in LAMPS.items():
        on = st["lamp"] == name
        col = rgb if on else tuple(v // 4 + 30 for v in rgb)
        d.rounded_rectangle([856, 40 + k * 44, 894, 80 + k * 44], 6, fill=col)
    # HMI panel
    d.rounded_rectangle([20, 20, 470, 150], 10, fill=(18, 24, 32))
    d.text((36, 32), "LINE 3  PACKING", font=FH, fill=(200, 210, 220))
    colour = (250, 90, 90) if st["hmi"].startswith("FAULT") else (245, 190, 60) if st["hmi"].startswith("CHANGE") else (90, 220, 120)
    d.text((36, 74), st["hmi"], font=FB, fill=colour)
    d.text((36, 110), f"Count {st['units']:>4}    t {t:5.1f}s", font=F, fill=(150, 160, 170))
    if sc.walker and sc.walker[0] <= t < sc.walker[1]:
        k = (t - sc.walker[0]) / (sc.walker[1] - sc.walker[0])
        px = int(GATE_X + 160 - 320 * k)
        d.ellipse([px - 16, 168, px + 16, 200], fill=(205, 170, 140))
        d.rounded_rectangle([px - 30, 200, px + 30, 360], 12, fill=(250, 220, 30))   # hi-vis
        d.rectangle([px - 26, 360, px + 26, 470], fill=(50, 60, 90))
    if sc.lighting != 1.0:
        img = Image.eval(img, lambda v: int(min(255, v * sc.lighting)))
    return img


def render(sc: Scenario, out: Path) -> dict:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required")
    out.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                             "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "26", str(out)],
                            stdin=subprocess.PIPE)
    for t, st in simulate(sc):
        proc.stdin.write(draw(sc, t, st).tobytes())
    proc.stdin.close()
    proc.wait()
    return truth(sc)


CAUSE = {"jam": "jam", "starved": "starved", "fault": "breakdown", "changeover": "planned_stop", "pause": "short_stop"}


TRAVEL_S = (GATE_X - CARTON / 2 + CARTON) / SPEED  # infeed to photo-eye at rated speed


def truth(sc: Scenario) -> dict:
    """Stops as the photo-eye sees them: any gap over 2 ideal cycles, from one cycle after the last
    carton to the next one (or the end of the clip). Each gets the cause of the scripted event behind it;
    an empty infeed shows up at the photo-eye one belt-travel later."""
    units = sc.units  # type: ignore[attr-defined]
    marks = units + [float(sc.seconds)]
    stops = []
    for a, b in zip(marks, marks[1:]):
        if b - a <= 2 * IDEAL_CYCLE:
            continue
        s0, s1 = a + IDEAL_CYCLE, b
        best, cause, code = 0.0, "unknown", None
        for e in sc.events:
            if e["type"] not in CAUSE:
                continue
            lag = TRAVEL_S if e["type"] == "starved" else 0.0
            ov = min(s1, e["end"] + lag) - max(s0, e["start"] + lag)
            if ov > best:
                best, cause, code = ov, CAUSE[e["type"]], e.get("code")
        stops.append({"cause": cause, "start": round(s0, 1), "end": round(s1, 1),
                      **({"fault_code": code or "E-114"} if cause == "breakdown" else {})})
    return {"units": len(units), "unit_times": units, "stops": stops,
            "slow": [{"start": e["start"], "end": e["end"], "factor": e["factor"]} for e in sc.events if e["type"] == "slow"]}


SAMPLES = [
    Scenario("line3_cam_A", events=[{"type": "jam", "start": 18, "end": 30}, {"type": "starved", "start": 40, "end": 50}]),
    Scenario("line3_cam_B", events=[{"type": "fault", "start": 14, "end": 27, "code": "E-114", "text": "MOTOR OVERLOAD"},
                                    {"type": "changeover", "start": 38, "end": 51}]),
    Scenario("line3_cam_C", events=[{"type": "slow", "start": 8, "end": 34, "factor": 0.7},
                                    {"type": "pause", "start": 44, "end": 49}]),
]


def main() -> int:
    gt = {}
    for sc in SAMPLES:
        gt[sc.name] = render(sc, ROOT / "samples" / "clips" / f"{sc.name}.mp4")
        print(sc.name, gt[sc.name]["units"], "units", [s["cause"] for s in gt[sc.name]["stops"]])
    (ROOT / "samples" / "ground_truth.json").write_text(json.dumps(gt, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
