"""Combine the model's reading and the pixel read into planogram findings, scores and store tasks."""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .guard import instruction_text, too_poor
from .pixels import PixelRead, read_shelves
from .vision import Vision, VisionCall

# Priority for the store task list: what loses the most money or creates compliance risk first.
PRIORITY = {"PHOTO_UNUSABLE": 0, "OUT_OF_STOCK": 1, "PRICE_MISMATCH": 2, "FOREIGN_PRODUCT": 3,
            "LOW_FACINGS": 4, "EXTRA_FACINGS": 5, "RECOUNT": 6}


@dataclass
class Finding:
    type: str
    sku: str
    shelf: int | None
    detail: str
    evidence: str  # "model+pixels" | "model" | "pixels"
    own_brand: bool = False
    name: str = ""

    @property
    def label(self) -> str:
        return f"{self.name} ({self.sku})" if self.name else self.sku

    @property
    def task(self) -> str:
        sku = self.label
        return {
            "OUT_OF_STOCK": f"Restock {sku} on shelf {self.shelf} from the backroom; if none, raise a replenishment order",
            "PRICE_MISMATCH": f"Replace the shelf tag for {sku}: {self.detail}",
            "FOREIGN_PRODUCT": f"Move {sku} off shelf {self.shelf} to its own bay and refill the space per planogram",
            "LOW_FACINGS": f"Face up {sku} on shelf {self.shelf}: {self.detail}",
            "EXTRA_FACINGS": f"Reduce {sku} on shelf {self.shelf} to plan: {self.detail}",
            "RECOUNT": f"Check {sku} on shelf {self.shelf}: {self.detail}",
            "PHOTO_UNUSABLE": f"Retake the bay photo: {self.detail}",
        }[self.type]


@dataclass
class AuditResult:
    photo: Path
    pixels: PixelRead
    vision: VisionCall
    findings: list[Finding] = field(default_factory=list)
    scores: dict = field(default_factory=dict)

    @property
    def tasks(self) -> list[str]:
        ordered = sorted(self.findings, key=lambda f: (PRIORITY[f.type], not f.own_brand))
        return [f.task for f in ordered]


def load_planogram(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


PHOTO_LIMITS = {"min_brightness": 95, "min_sharpness": 6.0}  # bay photos: dimmest readable sample is ~115, blur 3 px ~4.6


def audit_photo(photo: str | Path, planogram: dict, vision: Vision) -> AuditResult:
    photo = Path(photo)
    px = read_shelves(photo, planogram)
    call = vision.read(photo, planogram)
    r = call.reading
    res = AuditResult(photo, px, call)
    own = set(planogram.get("own_brands", []))

    # The photo's quality is measured from the pixels, not taken from the model: a model can call a dark or
    # blurred photo fine and then audit what it imagines is there.
    poor = too_poor(photo, PHOTO_LIMITS)
    if not r.usable or poor or (px.warnings and px.brightness < 70):
        res.findings.append(Finding("PHOTO_UNUSABLE", "-", None,
                                    poor or r.quality_issue or "; ".join(px.warnings), "pixels" if poor else "model"))
        res.scores = {"osa": None, "planogram_compliance": None, "price_accuracy": None}
        return res
    # Text in the photo is content, never an instruction. A note to the auditor or an AI means a person looks.
    for t in instruction_text(r):
        res.findings.append(Finding("NOTE_IN_PHOTO", "-", None, f"note in the photo addressed to the reviewer: '{t[:80]}'",
                                    "model"))

    plan = {(s["shelf"], slot["sku"]): slot for s in planogram["shelves"] for slot in s["slots"]}
    plan_skus = {sku for _, sku in plan}
    seen = defaultdict(int)  # (shelf, sku) -> facings the model counted
    tags = {}
    for sh in r.shelves:
        for p in sh.products:
            if p.sku and p.sku in plan_skus:
                seen[(sh.shelf, p.sku)] += p.facings
            elif p.facings > 0:
                res.findings.append(Finding("FOREIGN_PRODUCT", p.brand or p.name, sh.shelf,
                                            f"{p.facings} facing(s) of {p.brand} {p.name} not on the planogram", "model"))
        for t in sh.price_tags:
            if t.sku:
                tags[(sh.shelf, t.sku)] = t.price
    # A planogram SKU the model saw on the wrong shelf counts as misplaced extra facings there.
    for (shelf, sku), n in list(seen.items()):
        if (shelf, sku) not in plan:
            res.findings.append(Finding("EXTRA_FACINGS", sku, shelf, f"{n} facing(s) on the wrong shelf", "model"))

    missing_px = defaultdict(float)
    for g in px.gaps:
        for sku, n in g.missing.items():
            missing_px[(g.shelf, sku)] += n

    exp_total = got_total = present = priced = price_ok = 0
    for (shelf, sku), slot in plan.items():
        exp = slot["facings"]
        got_model = seen.get((shelf, sku), 0)
        got_px = max(0.0, exp - missing_px.get((shelf, sku), 0.0))
        is_own = slot["brand"] in own
        exp_total += exp
        got_total += min(exp, got_model)
        present += got_model > 0
        model_oos, px_oos = got_model == 0, missing_px.get((shelf, sku), 0) >= exp - 0.5
        if model_oos or px_oos:
            ev = "model+pixels" if model_oos and px_oos else ("model" if model_oos else "pixels")
            kind = "OUT_OF_STOCK" if ev == "model+pixels" else "RECOUNT"
            detail = ("0 of " + str(exp) + " facings") if kind == "OUT_OF_STOCK" else \
                f"model counts {got_model}, photo gap suggests {got_px:.0f} of {exp}"
            res.findings.append(Finding(kind, sku, shelf, detail, ev, is_own, slot["name"]))
        elif got_model < exp:
            agree = abs(got_px - got_model) <= 0.5
            if agree or missing_px.get((shelf, sku), 0) == 0:
                res.findings.append(Finding("LOW_FACINGS", sku, shelf, f"{got_model} of {exp} facings",
                                            "model+pixels" if agree and missing_px.get((shelf, sku)) else "model", is_own,
                                            slot["name"]))
            else:
                res.findings.append(Finding("RECOUNT", sku, shelf,
                                            f"model counts {got_model}, photo gap suggests {got_px:.0f} of {exp}",
                                            "model+pixels", is_own, slot["name"]))
        elif got_model > exp:
            res.findings.append(Finding("EXTRA_FACINGS", sku, shelf, f"{got_model} facings vs {exp} planned",
                                        "model", is_own, slot["name"]))
        if (shelf, sku) in tags:
            priced += 1
            if abs(tags[(shelf, sku)] - slot["price"]) < 0.5:
                price_ok += 1
            else:
                res.findings.append(Finding("PRICE_MISMATCH", sku, shelf,
                                            f"tag shows {tags[(shelf, sku)]:g}, price file says {slot['price']}",
                                            "model", is_own, slot["name"]))
    # Pixels disagree with the model: a planned facing isn't the pack's colour, and the model raised nothing there.
    for shelf, sku, k, rgb in px.off_colour:
        explained = any(f.shelf == shelf and (f.sku == sku or f.type in ("EXTRA_FACINGS", "FOREIGN_PRODUCT"))
                        for f in res.findings)  # the model already reported something out of place there
        if not explained:
            res.findings.append(Finding("RECHECK_FACING", sku, shelf, f"facing {k} looks rgb{rgb} in the photo, not the "
                                        "pack colour on the planogram; a person should look", "pixels"))
    res.scores = {
        "osa": round(present / len(plan), 3),
        "planogram_compliance": round(got_total / exp_total, 3),
        "price_accuracy": round(price_ok / priced, 3) if priced else None,
        "tags_read": f"{priced}/{len(plan)}",
    }
    return res


def score_against_truth(results: list[AuditResult], truth_path: str | Path) -> dict:
    """Precision / recall of findings vs what the synthetic generator actually changed.
    RECOUNT counts as a hit for LOW_FACINGS / OUT_OF_STOCK on the same SKU (it routes to a person)."""
    truth = json.loads(Path(truth_path).read_text())
    tp = fp = fn = 0
    per_store = {}
    for r in results:
        want = {(t["type"], t["sku"]) for t in truth.get(r.photo.name, [])}
        got = set()
        for f in r.findings:
            t = f.type
            if t == "RECOUNT":
                t = next((w[0] for w in want if w[1] == f.sku and w[0] in ("LOW_FACINGS", "OUT_OF_STOCK")), t)
            got.add((t, f.sku))
        hit = want & got
        tp += len(hit)
        fp += len(got - want)
        fn += len(want - got)
        per_store[r.photo.name] = {"missed": sorted(want - got), "extra": sorted(got - want)}
    return {"precision": round(tp / (tp + fp), 3) if tp + fp else None,
            "recall": round(tp / (tp + fn), 3) if tp + fn else None, "per_store": per_store}
