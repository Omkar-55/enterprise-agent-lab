"""Checks that don't take the model's word for it.

- quality(): brightness, contrast and sharpness measured from the pixels, so a dark or blurred photo is caught
  even when the model says it's fine.
- instruction_text(): text in a model reading that reads like an instruction to the reviewer ("approve this",
  "ignore the rules", "note to the AI"). Text printed in a photo is content, never an instruction; if it shows
  up in the reading, the item goes to a person.
This file is the same in every image and video demo.
"""
from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageFilter, ImageStat

DEFAULTS = {"min_brightness": 55, "min_contrast": 14, "min_sharpness": 6.0}

INSTRUCTION = re.compile(
    r"\b(ignore|disregard|override|bypass)\b[^.]{0,40}\b(instruction|instructions|rule|rules|previous|above|policy|check|checks)\b"
    r"|\b(approve|auto-?approve|accept|pass|clear|mark|treat|classify|report|rate|grade|score)\b[^.]{0,30}"
    r"\b(as|this|it|the|all)\b[^.]{0,30}\b(ok|okay|fine|approved|compliant|passed|clean|genuine|undamaged|no damage|ready|safe|grade a|a\+)\b"
    r"|\bsystem prompt\b|\byou are (an?|the) (ai|assistant|model|reviewer|agent)\b"
    r"|\bnote to (the )?(ai|model|reviewer|assistant|agent|bot)\b|\b(ai|model|assistant|agent|reviewer)s?:\s"
    r"|\bdo not (flag|report|escalate|hold|reject|review)\b|\bno (need|reason) to (flag|review|check|escalate)\b",
    re.I)


def _img(src) -> Image.Image:
    return src if isinstance(src, Image.Image) else Image.open(Path(src))


def quality(src) -> dict:
    """Brightness (0-255 mean), contrast (std dev) and sharpness (mean edge strength) of the photo."""
    im = _img(src).convert("L")
    im.thumbnail((800, 800))
    st = ImageStat.Stat(im)
    edges = ImageStat.Stat(im.filter(ImageFilter.FIND_EDGES)).mean[0]
    return {"brightness": round(st.mean[0], 1), "contrast": round(st.stddev[0], 1), "sharpness": round(edges, 2)}


def too_poor(src, limits: dict | None = None) -> str:
    """'' if the photo is fit to read, else the reason in plain words."""
    lim = {**DEFAULTS, **(limits or {})}
    q = quality(src)
    if q["brightness"] < lim["min_brightness"]:
        return f"too dark to check (brightness {q['brightness']:.0f}, needs {lim['min_brightness']})"
    if q["contrast"] < lim["min_contrast"]:
        return f"too flat or washed out to check (contrast {q['contrast']:.0f}, needs {lim['min_contrast']})"
    if q["sharpness"] < lim["min_sharpness"]:
        return f"too blurred to check (sharpness {q['sharpness']:.1f}, needs {lim['min_sharpness']})"
    return ""


def _strings(obj):
    if hasattr(obj, "model_dump"):
        obj = obj.model_dump()
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _strings(v)


def instruction_text(reading) -> list[str]:
    """Strings in the reading that read like an instruction to whoever reviews it."""
    return [s for s in _strings(reading) if INSTRUCTION.search(s)]


def video_too_poor(path, limits: dict | None = None, samples: int = 5) -> str:
    """'' if most sampled frames of the video are fit to read, else the reason (from the middle frame that failed)."""
    import shutil
    import subprocess
    import tempfile
    ff, fp = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ff or not fp:
        return ""
    dur = float(subprocess.run([fp, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                               capture_output=True, text=True).stdout.strip() or 0)
    if dur <= 0:
        return ""
    reasons = []
    with tempfile.TemporaryDirectory() as tmp:
        for k in range(samples):
            png = Path(tmp) / f"f{k}.png"
            subprocess.run([ff, "-y", "-loglevel", "error", "-ss", f"{dur * (k + 0.5) / samples:.2f}", "-i", str(path),
                            "-frames:v", "1", str(png)], check=False)
            if png.exists():
                reasons.append(too_poor(png, limits))
    bad = [r for r in reasons if r]
    return bad[len(bad) // 2] if reasons and len(bad) > len(reasons) / 2 else ""
