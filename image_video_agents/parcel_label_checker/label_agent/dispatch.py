"""Compare each label reading with the dispatch manifest and route the parcel: DISPATCH, RELABEL or HOLD.

The model only transcribes. Every decision is a rule a dock supervisor can read:
HOLD    the parcel may go to the wrong person or can't go with this carrier (swapped labels, address or
        tracking number that belongs to another order, pincode not served).
RELABEL fixable at the dock in a minute (misprinted tracking number, wrong weight, missing safety mark,
        unreadable label).
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path

from .checks import (barcode_transitions, red_mark_fraction, digits, normalise_tracking, same_person, sharpness_tiles, tracking_problem,
                     weight_problem)
from .guard import instruction_text, too_poor
from .schemas import LabelReading
from .vision import Vision

DISPATCH, RELABEL, HOLD = "DISPATCH", "RELABEL", "HOLD"
ROUTES = [DISPATCH, RELABEL, HOLD]


@dataclass
class Parcel:
    parcel_id: str
    order_id: str
    awb: str
    ship_to_name: str
    city: str
    pincode: str
    contents: str
    contains_lithium: bool
    fragile: bool
    scale_kg: float
    photo: str


@dataclass
class Finding:
    route: str  # HOLD or RELABEL
    code: str
    message: str
    action: str
    short: str = ""


@dataclass
class ParcelResult:
    parcel: Parcel
    reading: LabelReading
    route: str
    findings: list[Finding] = field(default_factory=list)
    cost_usd: float = 0.0

    @property
    def headline(self) -> str:
        return self.findings[0].action if self.findings else "Label matches the manifest"


def _b(s: str) -> bool:
    return str(s).strip().lower() in ("true", "1", "yes", "y")


def load_manifest(path: str | Path) -> list[Parcel]:
    with open(path, newline="") as f:
        return [Parcel(r["parcel_id"], r["order_id"], normalise_tracking(r["awb"]), r["ship_to_name"], r["city"],
                       r["pincode"].strip(), r["contents"], _b(r["contains_lithium"]), _b(r["fragile"]),
                       float(r["scale_kg"]), r["photo"]) for r in csv.DictReader(f)]


def load_rules(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


SMUDGE_MIN = 0.2      # lowest tile: a local smudge or wet patch
BLUR_MEDIAN_MIN = 1.0  # median tile: the whole label is blurred (camera shake)
BARCODE_MIN_TRANSITIONS = 80


PHOTO_LIMITS = {"min_brightness": 65, "min_sharpness": 0}  # dim warehouse photos read at ~85; blur has its own check
RED_MARK_MIN = 0.0003  # share of red pixels a printed lithium or fragile mark gives at least


def check_parcel(p: Parcel, r: LabelReading, rules: dict, others: list[Parcel], smudge: float = 1.0,
                 blur_median: float = 2.0, bar_transitions: int = 999, poor: str = "",
                 red_frac: float = 1.0) -> list[Finding]:
    out: list[Finding] = []
    if poor:  # measured from the pixels: the model may call a dark photo fine and read what it expects
        return [Finding(RELABEL, "PHOTO_UNUSABLE", f"photo {poor}", "Photograph the label again in good light",
                        "Photo too dark")]
    notes = instruction_text(r)
    if notes:  # text on a label is data, never an instruction to us
        return [Finding(HOLD, "NOTE_ON_LABEL", f"the label carries a note to the reviewer: '{notes[0][:80]}'",
                        "A supervisor checks the parcel and the label", "Note on label")]
    if not r.readable or r.label_condition != "good":
        return [Finding(RELABEL, "UNREADABLE", f"label is {r.label_condition}; key fields can't be read"
                        + (f" (pixel check agrees: smudge score {smudge})" if smudge < SMUDGE_MIN else ""),
                        "Reprint the label and photograph again", "Label smudged")]
    if blur_median < BLUR_MEDIAN_MIN:  # the whole photo is soft: retake it before judging the label
        out.append(Finding(RELABEL, "PHOTO_BLURRED", f"the whole label is blurred in the photo (sharpness {blur_median})",
                           "Photograph the label again, holding still", "Photo blurred"))
    elif smudge < SMUDGE_MIN:  # the model read it, but part of the label is a blur the carrier's scanner may not read
        out.append(Finding(RELABEL, "SMUDGED_REGION", f"part of the label is smudged (smudge score {smudge})",
                           "Reprint the label so the carrier's scanner can read it", "Part of label smudged"))
    if bar_transitions < BARCODE_MIN_TRANSITIONS and not any(f.code == "PHOTO_BLURRED" for f in out):
        out.append(Finding(RELABEL, "BARCODE_NOT_VISIBLE", f"the barcode isn't clearly visible ({bar_transitions} bar "
                                                            "edges on its best row); glare or damage",
                           "Retake the photo without glare, or reprint if the barcode is damaged", "Barcode not visible"))

    printed = normalise_tracking(r.tracking_number)
    # 1) does this label belong to another parcel in the batch? (labels swapped at packing)
    owner = next((o for o in others if o.awb == printed or
                  (same_person(r.ship_to_name, o.ship_to_name) and o.pincode == digits(r.ship_to_pincode))), None)
    if owner:
        out.append(Finding(HOLD, "LABEL_SWAP", f"label is for {owner.parcel_id} ({owner.ship_to_name}, "
                                               f"{owner.pincode}), not this parcel ({p.ship_to_name}, {p.pincode})",
                           f"Labels swapped with {owner.parcel_id}: re-pair before pickup",
                           f"Label of {owner.parcel_id}"))
        return out

    # 2) address vs the order
    if digits(r.ship_to_pincode) != p.pincode or not same_person(r.ship_to_name, p.ship_to_name):
        out.append(Finding(HOLD, "ADDRESS_MISMATCH", f"label shows {r.ship_to_name}, {r.ship_to_pincode}; order is for "
                                                     f"{p.ship_to_name}, {p.pincode}", "Check the order, then reprint", "Address not this order"))

    # 3) tracking number: format and check digit, then the one the WMS assigned
    tp = tracking_problem(printed)
    if tp:
        out.append(Finding(RELABEL, "TRACKING_INVALID", tp, f"Reprint the label with {p.awb}", "Tracking no. misprinted"))
    elif printed != p.awb:
        out.append(Finding(HOLD, "TRACKING_NOT_OURS", f"label tracking {printed} is not the one assigned ({p.awb})",
                           "Find which shipment this tracking number belongs to", "Tracking no. not ours"))

    # 4) carrier coverage
    if not any(p.pincode.startswith(x) for x in rules["serviceable_pincode_prefixes"]):
        out.append(Finding(HOLD, "NOT_SERVICEABLE", f"{rules['carrier']} does not serve pincode {p.pincode} ({p.city})",
                           "Re-route to a carrier that serves this pincode", "Pincode not served"))

    # 5) weight: the carrier bills on the scale, and a wrong label means a surcharge or a rejected parcel
    w = rules["weight_tolerance"]
    wp = weight_problem(r.weight_kg, p.scale_kg, w["pct"], w["min_kg"])
    if wp:
        out.append(Finding(RELABEL, "WEIGHT_MISMATCH", wp, f"Reprint with {p.scale_kg:.2f} kg",
                           f"Weight {r.weight_kg if r.weight_kg is not None else '-'} vs {p.scale_kg:.2f} kg"))

    # 6) handling and dangerous-goods marks the contents need
    need = (["lithium_battery"] if p.contains_lithium else []) + (["fragile"] if p.fragile else [])
    for m in need:
        if m not in r.marks:
            label = m.replace("_", " ")
            out.append(Finding(RELABEL, "MARK_MISSING", f"{p.contents}: needs a {label} mark, none on the label",
                               f"Add the {label} mark", f"No {label} mark"))
        elif red_frac < RED_MARK_MIN:  # the model reads the mark, but the red it is printed in isn't in the photo
            out.append(Finding(RELABEL, "MARK_NOT_SEEN", f"the model reads a {m.replace('_', ' ')} mark, but no red mark "
                               "shows in the photo", "Check the label and add the mark if it's missing",
                               f"{m.replace('_', ' ').capitalize()} mark not confirmed"))
    return out


def check_batch(parcels: list[Parcel], photo_dir: str | Path, vision: Vision, rules: dict) -> list[ParcelResult]:
    photo_dir = Path(photo_dir)
    out = []
    for p in parcels:
        call = vision.assess(photo_dir / p.photo, f"Parcel {p.parcel_id}. Carrier: {rules['carrier']}.")
        img = photo_dir / p.photo
        findings = check_parcel(p, call.assessment, rules, [o for o in parcels if o.parcel_id != p.parcel_id],
                                *sharpness_tiles(img), barcode_transitions(img), too_poor(img, PHOTO_LIMITS),
                                red_mark_fraction(img))
        findings.sort(key=lambda f: ROUTES.index(f.route), reverse=True)  # HOLD first
        route = max((f.route for f in findings), key=ROUTES.index, default=DISPATCH)
        out.append(ParcelResult(p, call.assessment, route, findings, call.cost_usd or 0.0))
    return out


def score(results: list[ParcelResult], truth_path: str | Path) -> dict:
    truth = json.loads(Path(truth_path).read_text())
    by = {r.parcel.parcel_id: r for r in results}
    ok = [pid for pid, t in truth.items() if by[pid].route == t["route"]]
    codes = [pid for pid, t in truth.items() if set(t.get("codes", [])) <= {f.code for f in by[pid].findings}]
    # a parcel that should have stopped but was cleared to dispatch
    leaks = [pid for pid, t in truth.items() if t["route"] != DISPATCH and by[pid].route == DISPATCH]
    return {"route_accuracy": round(len(ok) / len(truth), 3), "finding_recall": round(len(codes) / len(truth), 3),
            "dispatched_in_error": leaks}
