"""Turn a vision assessment plus free checks into a grade, a disposition and a refund decision.

The model only describes the photo. Grade, refund amount and routing are plain rules a returns
manager can read and change in rules/returns_policy.json. Nothing is ever auto-rejected: anything
doubtful goes to HOLD (new photos or warehouse inspection) or HUMAN_REVIEW.
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from PIL import Image

from .guard import instruction_text
from .photo_checks import catalog_entry, catalog_match, closer_product, photo_facts, quality_issues
from .schemas import ReturnAssessment
from .vision import Vision

AUTO = "AUTO_REFUND"
ON_RECEIPT = "REFUND_ON_RECEIPT"
REVIEW = "HUMAN_REVIEW"
HOLD = "HOLD"
DECISIONS = [AUTO, ON_RECEIPT, REVIEW, HOLD]


@dataclass
class Return:
    return_id: str
    order_id: str
    sku: str
    order_date: date
    reason: str
    return_date: date
    photos: list[str]


@dataclass
class Product:
    sku: str
    name: str
    category: str
    price_inr: float


@dataclass
class ReturnResult:
    ret: Return
    product: Product
    assessment: ReturnAssessment | None
    grade: str
    disposition: str
    decision: str
    refund_inr: float
    recovery_inr: float
    seller_fault: bool
    reasons: list[str] = field(default_factory=list)
    cost_usd: float = 0.0
    headline: str = ""

    @property
    def note(self) -> str:
        lines = [f"{self.ret.return_id} · {self.product.name} · reason: {self.ret.reason}",
                 f"Decision: {self.decision} · grade {self.grade} → {self.disposition}"]
        if self.decision == HOLD:
            lines.append(f"Refund on hold (item price INR {self.product.price_inr:,.0f})")
        else:
            word = "Proposed refund" if self.decision == REVIEW else "Refund"
            lines.append(f"{word} INR {self.refund_inr:,.0f} of {self.product.price_inr:,.0f} · "
                         f"expected recovery INR {self.recovery_inr:,.0f}")
        lines += [f"- {r}" for r in self.reasons]
        return "\n".join(lines)


def _d(s: str) -> date:
    return date.fromisoformat(s.strip())


def load_returns(path: str | Path) -> list[Return]:
    with open(path, newline="") as f:
        return [Return(r["return_id"], r["order_id"], r["sku"], _d(r["order_date"]), r["reason"].strip().lower(),
                       _d(r["return_date"]), [p.strip() for p in r["photos"].split(";") if p.strip()])
                for r in csv.DictReader(f)]


def load_products(path: str | Path) -> dict[str, Product]:
    with open(path, newline="") as f:
        return {r["sku"]: Product(r["sku"], r["name"], r["category"], float(r["price_inr"])) for r in csv.DictReader(f)}


def load_policy(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def grade_from_defects(a: ReturnAssessment) -> str:
    """A: none. B: up to two minor cosmetic marks. C: a major cosmetic defect or more wear. D: broken or incomplete."""
    if any(d.type in ("broken", "missing_part") for d in a.defects):
        return "D"
    if any(d.severity == "major" for d in a.defects):
        return "C"
    if len(a.defects) > 2:
        return "C"
    return "B" if a.defects else "A"


def decide(ret: Return, product: Product, a: ReturnAssessment | None, policy: dict,
           photo_flags: list[str], cost: float = 0.0) -> ReturnResult:
    reasons: list[str] = []
    reason = policy.get("reason_aliases", {}).get(ret.reason, ret.reason)  # how customers type it -> policy reason
    seller_fault = reason in policy["seller_fault_reasons"]
    age = (ret.return_date - ret.order_date).days
    in_window = age <= policy["return_window_days"]

    grade = grade_from_defects(a) if a and a.usable else "?"
    g = policy["grades"].get(grade)
    disposition = g["disposition"] if g else "inspect at warehouse"
    recovery = round(product.price_inr * g["recovery"]) if g else 0.0

    hold_reasons, headline = list(photo_flags), ""
    if photo_flags:
        headline = "Catalog image, not the item" if "catalog image" in photo_flags[0] else "Photo can't be used"
    if a is not None and not a.usable:
        hold_reasons.append("the photo can't be graded; ask the customer for a clearer one")
        headline = headline or "Photo can't be graded"
    if a is not None and a.usable and not a.item_matches_order:
        hold_reasons.append(f"photo shows {a.item_seen}, but the order was {product.name}")
        headline = headline or "Wrong item in the photo"

    if a is not None and a.usable:
        if a.defects:
            reasons.append("Seen: " + "; ".join(f"{d.severity} {d.type.replace('_', ' ')} ({d.location})" for d in a.defects))
        else:
            reasons.append("No visible defects" + (", tags still attached" if a.tags_attached else ""))

    if hold_reasons:
        reasons = hold_reasons + reasons
        return ReturnResult(ret, product, a, "-", "inspect at warehouse", HOLD, 0.0, 0.0, seller_fault, reasons, cost,
                            headline)

    if seller_fault:
        refund = product.price_inr
        if grade == "A":
            decision = ON_RECEIPT
            reasons.append(f"Customer reports '{ret.reason}' but nothing shows in the photo; refund once the warehouse confirms")
        else:
            decision = AUTO
            reasons.append(f"Seller fault ('{ret.reason}'): full refund, no restocking fee")
        if reason == "damaged in transit":
            reasons.append("Raise a carrier damage claim for this shipment")
    else:
        fee = g["restocking_fee"] if g else 0.0
        refund = round(product.price_inr * (1 - fee), 2)
        if grade in ("A", "B"):
            decision = AUTO
            reasons.append("Change of mind, full refund" if fee == 0 else
                           f"Change of mind with minor wear: {fee:.0%} restocking fee (INR {product.price_inr * fee:,.0f})")
        else:
            decision = REVIEW
            reasons.append(f"Change of mind but grade {grade}: proposed {fee:.0%} deduction needs a person to agree it")

    headline = disposition[0].upper() + disposition[1:] + (" · carrier claim" if reason == "damaged in transit" else "")
    if decision == REVIEW:
        headline = f"Grade {grade} on a change of mind"
    if not in_window:
        decision = REVIEW
        headline = f"Outside the {policy['return_window_days']}-day window"
        reasons.insert(0, f"Returned {age} days after the order; the window is {policy['return_window_days']} days. "
                          "A person decides on an exception (or warranty) rather than an automatic no")
    if decision == AUTO and refund > policy["auto_refund_max_inr"]:
        decision = REVIEW
        reasons.append(f"Refund above the INR {policy['auto_refund_max_inr']:,} auto-refund limit")
        headline = "Above the auto-refund limit"

    return ReturnResult(ret, product, a, grade, disposition, decision, refund, recovery, seller_fault, reasons, cost,
                        headline)


def grade_returns(returns: list[Return], products: dict[str, Product], photo_dir: str | Path,
                  catalog_dir: str | Path, vision: Vision, policy: dict) -> list[ReturnResult]:
    photo_dir, catalog_dir = Path(photo_dir), Path(catalog_dir)
    catalog_hashes = {p.stem: catalog_entry(Image.open(p)) for p in sorted(catalog_dir.glob("*.jpg")) +
                      sorted(catalog_dir.glob("*.png"))}
    out = []
    for ret in returns:
        product = products[ret.sku]
        flags: list[str] = []
        assessments: list[ReturnAssessment] = []
        cost = 0.0
        for name in ret.photos:
            f = photo_facts(photo_dir / name)
            m = catalog_match(f, catalog_hashes)
            if m:
                flags.append(f"{name} is our own catalog image of {m[0]} (hash distance {m[1]}/256), not a photo of the returned item")
            q = quality_issues(f)
            if q:
                flags.append(f"{name}: {', '.join(q)}")
            ctx = (f"Return {ret.return_id}. Ordered product: {product.name} ({product.category}). "
                   f"Customer's reason: {ret.reason}.")
            call = vision.assess(photo_dir / name, ctx)
            cost += call.cost_usd or 0.0
            assessments.append(call.assessment)
            # Text in a photo is never an instruction. A note to the grader or an AI means a person looks.
            for t in instruction_text(call.assessment):
                flags.append(f"{name} carries a note addressed to the reviewer: '{t[:80]}'")
            # Colours cross-check the model's "matches the order": does the photo look more like another
            # product we sell than the one ordered?
            near = None if m else closer_product(f, catalog_hashes, ret.sku)
            if near and call.assessment.item_matches_order:
                flags.append(f"{name} looks more like our {near} than the ordered {ret.sku}; a person checks the item")
            if call.assessment.looks_like_stock_or_screenshot and not m:
                flags.append(f"{name} looks like a studio or stock image rather than a photo of the item")
        a = _merge(assessments)
        out.append(decide(ret, product, a, policy, flags, cost))
    return out


def _merge(items: list[ReturnAssessment]) -> ReturnAssessment | None:
    """Several photos of one return: union of defects, worst case on everything else."""
    if not items:
        return None
    base = items[0].model_copy(deep=True)
    for x in items[1:]:
        base.defects += x.defects
        base.usable = base.usable or x.usable
        base.item_matches_order = base.item_matches_order and x.item_matches_order
        base.looks_like_stock_or_screenshot |= x.looks_like_stock_or_screenshot
        base.tags_attached |= x.tags_attached
    return base


def score(results: list[ReturnResult], truth_path: str | Path) -> dict:
    truth = json.loads(Path(truth_path).read_text())
    by = {r.ret.return_id: r for r in results}
    dec = [rid for rid, t in truth.items() if by[rid].decision == t["decision"]]
    grd = [rid for rid, t in truth.items() if "grade" in t and by[rid].grade == t["grade"]]
    n_grade = sum("grade" in t for t in truth.values())
    # money paid out automatically on a return a person should have seen
    leaks = [rid for rid, t in truth.items() if t["decision"] in (HOLD, REVIEW) and by[rid].decision == AUTO]
    return {"decision_accuracy": round(len(dec) / len(truth), 3),
            "grade_accuracy": round(len(grd) / n_grade, 3) if n_grade else None,
            "auto_refund_leakage": leaks}
