"""Pixel cross-checks on a diagram image: boxes are counted from their fills, independent of the model."""
from __future__ import annotations

from PIL import Image
def count_boxes(path, min_frac=0.003) -> int:
    """Filled component boxes (pastel fills, as diagram tools draw them), counted as connected regions."""
    im = Image.open(path).convert("RGB")
    im.thumbnail((450, 450))
    w, h = im.size
    px = im.load()
    fill = [[False]*w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            mx, mn = max(r, g, b), min(r, g, b)
            fill[y][x] = mn > 140 and (mx - mn >= 12 or mx < 240)
    seen = [[False]*w for _ in range(h)]
    n = 0
    for y in range(h):
        for x in range(w):
            if fill[y][x] and not seen[y][x]:
                st = [(x, y)]; seen[y][x] = True; a = 0
                while st:
                    cx, cy = st.pop(); a += 1
                    for nx, ny in ((cx+1, cy), (cx-1, cy), (cx, cy+1), (cx, cy-1)):
                        if 0 <= nx < w and 0 <= ny < h and fill[ny][nx] and not seen[ny][nx]:
                            seen[ny][nx] = True; st.append((nx, ny))
                if a >= min_frac * w * h:
                    n += 1
    return n
