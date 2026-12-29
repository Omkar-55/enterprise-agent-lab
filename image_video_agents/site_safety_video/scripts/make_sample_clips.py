"""Generate three synthetic overhead warehouse camera clips (20 s, 5 fps) and the true positions.

People are simple figures: hi-vis vest = fluorescent torso, hard hat = white circle on the head. The site,
people and events are made up. Writes samples/clips/*.mp4 and samples/scene_truth.json.

python scripts/make_sample_clips.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H, FPS, DUR = 640, 360, 5, 20
HIVIS, DULL = (214, 255, 0), (70, 80, 110)


def lerp(a, b, f):
    return a + (b - a) * max(0.0, min(1.0, f))


# each person: list of (t, x, y) waypoints in pixels, vest and hard hat flags, and the seconds they're visible
CLIPS = {
    "dock_cam_A": {"people": [
        {"path": [(0, 350, 120), (20, 600, 130)], "vest": True, "hat": True},
        {"path": [(4, 600, 300), (16, 380, 290)], "vest": False, "hat": False, "from": 4, "to": 16},
    ], "forklift": None},
    "dock_cam_B": {"people": [
        {"path": [(0, 90, 80), (20, 120, 300)], "vest": True, "hat": False},        # racking, no hard hat
        {"path": [(7, 420, 160), (12, 440, 310)], "vest": True, "hat": True, "from": 7, "to": 12},  # crosses lane
    ], "forklift": {"path": [(3, 660, 225), (17, 210, 225)], "from": 3, "to": 17}},
    "dock_cam_C": {"people": [
        {"path": [(0, 120, 100), (20, 160, 320)], "vest": True, "hat": True},
        {"path": [(0, 560, 320), (20, 400, 120)], "vest": True, "hat": False},
    ], "forklift": None},
}


def pos(path, t):
    (t0, x0, y0), (t1, x1, y1) = path[0], path[-1]
    f = (t - t0) / (t1 - t0)
    return lerp(x0, x1, f), lerp(y0, y1, f)


def visible(obj, t):
    return obj.get("from", 0) <= t <= obj.get("to", DUR)


def frame(clip, t):
    img = Image.new("RGB", (W, H), (150, 152, 156))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 12)
    d.rectangle((0, 0, int(0.28 * W), H), fill=(110, 112, 118))  # racking aisle on the left
    for y in range(10, H, 40):
        d.rectangle((8, y, int(0.28 * W) - 8, y + 22), fill=(60, 90, 160))
    ly0, ly1 = int(0.53 * H), int(0.72 * H)
    for x in range(0, W, 30):
        d.rectangle((x, ly0 - 3, x + 16, ly0), fill=(250, 204, 21))
        d.rectangle((x, ly1, x + 16, ly1 + 3), fill=(250, 204, 21))
    d.text((W - 120, ly0 + 4), "FORKLIFT LANE", font=f, fill=(250, 204, 21))
    d.text((6, H - 16), f"{clip}  {int(t // 60):02d}:{t % 60:05.2f}", font=f, fill="white")
    spec = CLIPS[clip]
    fl = spec["forklift"]
    if fl and visible(fl, t):
        x, y = pos(fl["path"], t)
        d.rectangle((x - 40, y - 22, x + 40, y + 22), fill=(234, 88, 12))
        d.rectangle((x - 58, y - 14, x - 40, y + 14), fill=(40, 40, 40))  # forks
    for p in spec["people"]:
        if not visible(p, t):
            continue
        x, y = pos(p["path"], t)
        d.ellipse((x - 9, y - 30, x + 9, y - 12), fill=(240, 240, 240) if p["hat"] else (120, 85, 60))
        d.rectangle((x - 13, y - 12, x + 13, y + 14), fill=HIVIS if p["vest"] else DULL)
        d.rectangle((x - 11, y + 14, x - 3, y + 34), fill=(40, 45, 60))
        d.rectangle((x + 3, y + 14, x + 11, y + 34), fill=(40, 45, 60))
    return img


def truth_at(clip, t):
    spec = CLIPS[clip]
    people = []
    for p in spec["people"]:
        if visible(p, t):
            x, y = pos(p["path"], t)
            box = [max(0, min(1000, v)) for v in (round((y - 32) / H * 1000), round((x - 16) / W * 1000),
                                                  round((y + 36) / H * 1000), round((x + 16) / W * 1000))]
            people.append({"box": box, "vest": p["vest"], "hard_hat": p["hat"]})
    fl = spec["forklift"]
    forklift = None
    if fl and visible(fl, t):
        x, y = pos(fl["path"], t)
        forklift = [round((y - 24) / H * 1000), round((x - 60) / W * 1000), round((y + 24) / H * 1000),
                    round((x + 42) / W * 1000)]
    return {"people": people, "forklift": forklift}


def main():
    out = ROOT / "samples" / "clips"
    out.mkdir(parents=True, exist_ok=True)
    truth = {}
    for clip in CLIPS:
        tmp = Path(tempfile.mkdtemp())
        for i in range(DUR * FPS):
            frame(clip, i / FPS).save(tmp / f"f{i:04d}.png")
        subprocess.run([shutil.which("ffmpeg"), "-y", "-loglevel", "error", "-framerate", str(FPS), "-i",
                        str(tmp / "f%04d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
                        str(out / f"{clip}.mp4")], check=True)
        shutil.rmtree(tmp)
        truth[clip] = {str(s): truth_at(clip, float(s)) for s in range(DUR)}
    (ROOT / "samples" / "scene_truth.json").write_text(json.dumps(truth, indent=1))
    print("wrote", len(CLIPS), "clips")


if __name__ == "__main__":
    main()
