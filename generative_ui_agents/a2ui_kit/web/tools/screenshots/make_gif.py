"""usage: python make_gif.py <frames dir> <out.gif> [width]"""
import json
import sys
from pathlib import Path

from PIL import Image

src, out = Path(sys.argv[1]), sys.argv[2]
width = int(sys.argv[3]) if len(sys.argv) > 3 else 880
durations = json.loads((src / "durations.json").read_text())
frames = []
for f in sorted(src.glob("f*.png")):
    im = Image.open(f).convert("RGB")
    im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    frames.append(im.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE))
frames[0].save(out, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True, disposal=1)
print(out, len(frames), "frames", Path(out).stat().st_size // 1024, "KB")
