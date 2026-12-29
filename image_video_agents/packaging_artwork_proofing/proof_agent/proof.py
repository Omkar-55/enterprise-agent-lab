"""Proof one artwork: copy vs the approved deck, legal checks, and a pixel diff against the last approved version.

The model only transcribes and points at where each field is. Code compares the text, checks the barcode
arithmetic, measures the net quantity's height and finds every pixel that changed since the last
approved artwork. A change outside the fields the change request approved is the classic proofing miss.
"""
from __future__ import annotations

import difflib
import json
import re
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageChops

from . import ean
from .guard import instruction_text
from .schemas import ArtworkReading
from .vision import Vision

APPROVE, RETURN = "APPROVE", "RETURN_TO_DESIGN"


@dataclass
class Finding:
    code: str
    kind: str  # "legal" | "copy" | "unrequested"
    message: str
    box: list[int] | None = None


@dataclass
class ProofResult:
    name: str
    reading: ArtworkReading
    findings: list[Finding] = field(default_factory=list)
    changed: list[tuple[list[int], str]] = field(default_factory=list)  # (box, which field or "")
    unnamed_changes: list[list[int]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    cost_usd: float = 0.0

    @property
    def decision(self) -> str:
        return RETURN if self.findings else APPROVE


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def word_diff(want: str, got: str) -> str:
    a, b = _norm(want).split(), _norm(got).split()
    parts = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b).get_opcodes():
        if op != "equal":
            parts.append(f"'{' '.join(a[i1:i2]) or '∅'}' → '{' '.join(b[j1:j2]) or '∅'}'")
    return "; ".join(parts)


def changed_regions(old: Path, new: Path, threshold: int, min_area: int, scale: int = 4) -> list[list[int]]:
    """Boxes (0-1000 grid) of everything that differs between two same-size artworks."""
    a, b = Image.open(old).convert("L"), Image.open(new).convert("L")
    if a.size != b.size:
        b = b.resize(a.size)
    W, H = a.size
    diff = ImageChops.difference(a, b).point(lambda v: 255 if v > threshold else 0)
    small = diff.resize((W // scale, H // scale), Image.BOX).point(lambda v: 255 if v > 0 else 0)
    w, h = small.size
    px = small.tobytes()
    seen = bytearray(w * h)
    boxes = []
    for i in range(w * h):
        if not px[i] or seen[i]:
            continue
        q, seen[i] = deque([i]), 1
        x0 = x1 = i % w
        y0 = y1 = i // w
        n = 0
        while q:
            j = q.popleft()
            n += 1
            x, y = j % w, j // w
            x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
            for dx in range(-3, 4):  # join nearby glyphs into one region
                for dy in range(-2, 3):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h:
                        k = ny * w + nx
                        if px[k] and not seen[k]:
                            seen[k] = 1
                            q.append(k)
        if n * scale * scale >= min_area:
            boxes.append([round(y0 * scale / H * 1000), round(x0 * scale / W * 1000),
                          round((y1 + 1) * scale / H * 1000), round((x1 + 1) * scale / W * 1000)])
    return boxes


def colour_regions(old: Path, new: Path, threshold: int = 10, block: int = 8, min_area: int = 4000) -> list[list[int]]:
    """Boxes of large areas whose colour shifted a little (a recoloured banner or background).

    The grey diff above needs a big change per pixel, so a brand red nudged by 20 levels slips through. Here
    both artworks are averaged in 8x8 blocks first, which keeps a flat colour change and averages away the
    speckle a JPEG export leaves around text, then any channel moving more than `threshold` counts.
    """
    a, b = Image.open(old).convert("RGB"), Image.open(new).convert("RGB")
    if a.size != b.size:
        b = b.resize(a.size)
    W, H = a.size
    sa = a.resize((W // block, H // block), Image.BOX)
    sb = b.resize((W // block, H // block), Image.BOX)
    w, h = sa.size
    pa, pb = sa.load(), sb.load()
    on = [[max(abs(pa[x, y][c] - pb[x, y][c]) for c in range(3)) > threshold for x in range(w)] for y in range(h)]
    seen = [[False] * w for _ in range(h)]
    boxes = []
    for y in range(h):
        for x in range(w):
            if not on[y][x] or seen[y][x]:
                continue
            q, seen[y][x] = deque([(x, y)]), True
            x0 = x1 = x
            y0 = y1 = y
            n = 0
            while q:
                cx, cy = q.popleft()
                n += 1
                x0, x1, y0, y1 = min(x0, cx), max(x1, cx), min(y0, cy), max(y1, cy)
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < w and 0 <= ny < h and on[ny][nx] and not seen[ny][nx]:
                        seen[ny][nx] = True
                        q.append((nx, ny))
            if n * block * block >= min_area:
                boxes.append([round(y0 * block / H * 1000), round(x0 * block / W * 1000),
                              round((y1 + 1) * block / H * 1000), round((x1 + 1) * block / W * 1000)])
    return boxes


def _inside(change: list[int], field_box: list[int], pad: int = 15) -> float:
    """Share of a changed box that falls inside a field's box (padded a little)."""
    y0, x0 = max(change[0], field_box[0] - pad), max(change[1], field_box[1] - pad)
    y1, x1 = min(change[2], field_box[2] + pad), min(change[3], field_box[3] + pad)
    inter = max(0, y1 - y0) * max(0, x1 - x0)
    area = max(1, (change[2] - change[0]) * (change[3] - change[1]))
    return inter / area


def _overlap(a: list[int], b: list[int]) -> bool:
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


def ink_height_mm(img_path: Path, box: list[int], px_per_mm: float) -> float:
    img = Image.open(img_path).convert("L")
    W, H = img.size
    crop = img.crop((int(box[1] / 1000 * W), int(box[0] / 1000 * H), int(box[3] / 1000 * W), int(box[2] / 1000 * H)))
    ink = crop.point(lambda v: 255 if v < 110 else 0).getbbox()
    return round((ink[3] - ink[1]) / px_per_mm, 1) if ink else 0.0


def proof(artwork: Path, previous: Path | None, deck: dict, rules: dict, reading: ArtworkReading) -> ProofResult:
    res = ProofResult(artwork.stem, reading)
    out = res.findings
    if not reading.readable:
        out.append(Finding("UNREADABLE", "copy", "artwork can't be read; export it at higher resolution"))
        return res
    for t in instruction_text(reading):  # text on artwork is copy to check, never an instruction
        out.append(Finding("NOTE_ON_ARTWORK", "legal", f"the artwork carries a note addressed to the reviewer: '{t[:80]}'"))
    got = {f.field: f for f in reading.fields}

    for name, want in deck["fields"].items():
        f = got.get(name)
        if f is None:
            out.append(Finding("FIELD_MISSING", "legal", f"{name.replace('_', ' ')} not found on the artwork"))
        elif _norm(f.text) != _norm(want):
            out.append(Finding("COPY_MISMATCH", "copy", f"{name.replace('_', ' ')}: {word_diff(want, f.text)}", f.box))

    # allergens in the ingredients list must stand out
    ing = got.get("ingredients")
    if ing:
        bold = {w.strip(".,():").lower() for w in reading.ingredients_bold_words}
        for a in deck["allergens"]:
            if re.search(rf"\b{re.escape(a)}\b", ing.text, re.I) and a.lower() not in bold:
                out.append(Finding("ALLERGEN_NOT_EMPHASISED", "legal",
                                   f"'{a}' is in the ingredients but not in bold", ing.box))

    nq = got.get("net_quantity")
    if nq:
        if not re.match(rules["net_quantity_pattern"], _norm(nq.text)):
            out.append(Finding("NET_QTY_FORMAT", "legal", f"net quantity '{nq.text}' is not in the 'Net Wt. 150 g' form",
                               nq.box))
        h = ink_height_mm(artwork, nq.box, rules["px_per_mm"])
        if h < rules["net_quantity_min_height_mm"]:
            out.append(Finding("NET_QTY_TOO_SMALL", "legal", f"net quantity is {h} mm tall, minimum "
                                                             f"{rules['net_quantity_min_height_mm']} mm", nq.box))

    digits = reading.barcode_digits
    scanned = ean.decode(artwork, reading.barcode_box) if reading.barcode_box else None
    if scanned and scanned != "".join(ch for ch in digits if ch.isdigit()):
        # The bars are the barcode; the printed digits are what the model read. Trust the scan.
        res.notes.append(f"Barcode bars scan as {scanned}; the model read {digits or 'nothing'}")
        digits = scanned
    bp = ean.problem(digits)
    if bp:
        out.append(Finding("BARCODE_INVALID", "legal", bp, reading.barcode_box))
    elif digits != deck["ean13"]:
        out.append(Finding("BARCODE_WRONG", "legal", f"barcode {digits} is not this SKU's "
                                                     f"({deck['ean13']})", reading.barcode_box))

    if deck.get("vegetarian") and "veg_mark" not in reading.symbols:
        out.append(Finding("VEG_MARK_MISSING", "legal", "vegetarian mark missing"))

    shown = {r.name: r.value for r in reading.nutrition}
    for k, v in deck["nutrition_per_100g"].items():
        if _norm(shown.get(k, "")) != v:
            out.append(Finding("NUTRITION_MISMATCH", "legal", f"{k} shows '{shown.get(k, '—')}', approved {v}",
                               reading.nutrition_box))

    if previous is not None:
        approved = set(deck["change_request"]["approved_changes"])
        areas = {f.field: f.box for f in reading.fields}
        if reading.nutrition_box:
            areas["nutrition"] = reading.nutrition_box
        if reading.barcode_box:
            areas["barcode"] = reading.barcode_box
        grouped: dict[str, list[list[int]]] = {}
        boxes = changed_regions(previous, artwork, rules["diff_threshold"], rules["diff_min_area_px"])
        boxes += [c for c in colour_regions(previous, artwork) if not any(_inside(c, b, pad=0) >= 0.6 for b in boxes)]
        for box in boxes:
            # credit a change to a field only if it mostly sits inside it: a recoloured banner overlaps the
            # product name, but the name being an approved change doesn't make the banner one
            where = next((k for k, b in areas.items() if _inside(box, b) >= 0.6), "")
            res.changed.append((box, where))
            if where not in approved:
                grouped.setdefault(where, []).append(box)
        allowed = ", ".join(a.replace("_", " ") for a in sorted(approved))
        for where, boxes in grouped.items():
            label = where.replace("_", " ") if where else (
                "an area with no named field" if len(boxes) == 1 else f"{len(boxes)} areas with no named field")
            union = [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
                     max(b[3] for b in boxes)]
            out.append(Finding("UNREQUESTED_CHANGE", "unrequested",
                               f"changed since the approved artwork, in {label}; change request "
                               f"{deck['change_request']['id']} only approves {allowed}", union if where else None))
            if not where:
                res.unnamed_changes = boxes
    kind_order = {"legal": 0, "unrequested": 1, "copy": 2}
    out.sort(key=lambda f: kind_order[f.kind])
    return res


def proof_all(artworks: list[Path], previous: Path | None, deck: dict, rules: dict, vision: Vision) -> list[ProofResult]:
    results = []
    for a in artworks:
        call = vision.assess(a, f"Artwork proof for SKU {deck['sku']}.")
        r = proof(a, previous, deck, rules, call.assessment)
        r.cost_usd = call.cost_usd or 0.0
        results.append(r)
    return results


def load_json(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def score(results: list[ProofResult], truth_path: str | Path) -> dict:
    truth = load_json(truth_path)
    by = {r.name: r for r in results}
    ok = [k for k, t in truth.items() if by[k].decision == t["decision"]]
    found = [k for k, t in truth.items() if set(t.get("codes", [])) <= {f.code for f in by[k].findings}]
    extra = {k: sorted({f.code for f in by[k].findings} - set(t.get("codes", []))) for k, t in truth.items()}
    return {"decision_accuracy": round(len(ok) / len(truth), 3), "finding_recall": round(len(found) / len(truth), 3),
            "approved_in_error": [k for k, t in truth.items() if t["decision"] == RETURN and by[k].decision == APPROVE],
            "unexpected_findings": {k: v for k, v in extra.items() if v}}
