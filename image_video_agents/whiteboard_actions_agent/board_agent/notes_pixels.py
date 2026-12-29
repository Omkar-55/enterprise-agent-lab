"""Find sticky notes by colour in the photo, so a note the model skipped is noticed."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from pathlib import Path

from PIL import Image


@dataclass
class Blob:
    colour: str
    box: tuple[int, int, int, int]  # x0, y0, x1, y1 in full-resolution pixels
    area: int

    @property
    def centre(self) -> tuple[int, int]:
        return (self.box[0] + self.box[2]) // 2, (self.box[1] + self.box[3]) // 2


def find_notes(path: str | Path, colours: dict[str, list[int]], tol: int = 36, min_area: int = 6000,
               scale: int = 6) -> list[Blob]:
    img = Image.open(path).convert("RGB")
    small = img.resize((img.width // scale, img.height // scale))
    W, H = small.size
    px = small.load()
    label = [[None] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            c = px[x, y]
            for name, rgb in colours.items():
                if all(abs(a - b) <= tol for a, b in zip(c, rgb)):
                    label[y][x] = name
                    break
    seen = [[False] * W for _ in range(H)]
    blobs = []
    for y in range(H):
        for x in range(W):
            name = label[y][x]
            if name is None or seen[y][x]:
                continue
            q, n = deque([(x, y)]), 0
            seen[y][x] = True
            x0 = x1 = x
            y0 = y1 = y
            while q:
                cx, cy = q.popleft()
                n += 1
                x0, x1, y0, y1 = min(x0, cx), max(x1, cx), min(y0, cy), max(y1, cy)
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < W and 0 <= ny < H and not seen[ny][nx] and label[ny][nx] == name:
                        seen[ny][nx] = True
                        q.append((nx, ny))
            if n * scale * scale >= min_area:
                blobs.append(Blob(name, (x0 * scale, y0 * scale, (x1 + 1) * scale, (y1 + 1) * scale), n * scale * scale))
    return sorted(blobs, key=lambda b: (b.box[0], b.box[1]))


def column_of(x: int, width: int, split: list[float], names: list[str]) -> str:
    f = x / width
    for i, s in enumerate(split):
        if f < s:
            return names[i]
    return names[len(split)]
