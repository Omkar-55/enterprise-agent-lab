"""Per SKU: deterministic checks -> vision -> cross-checks -> copy checks -> auto-fix -> verdict."""
from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from .copy_checks import banned_hits, check_copy
from .image_checks import Issue, check_image, same_color_family
from .pricing import cost_usd
from .remediate import remediate
from .schemas import SKU, VisionResult, load_skus
from .vision import VisionBackend

PASS, AUTO_FIXED, NEEDS_HUMAN = "PASS", "AUTO_FIXED", "NEEDS_HUMAN"


@dataclass
class SKUResult:
    sku: SKU
    status: str
    image: Path
    fixed_image: Path | None
    image_issues: list[Issue]
    vision_issues: list[Issue]
    copy_issues: list[Issue]
    vision: VisionResult | None
    detected_color: str
    actions: list[str] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None

    @property
    def all_issues(self) -> list[Issue]:
        return self.image_issues + self.vision_issues + self.copy_issues


def load_rules(path: str | Path) -> dict:
    return {k: v for k, v in json.loads(Path(path).read_text()).items() if not k.startswith("_")}


def vision_issues(v: VisionResult, sku: SKU, detected_color: str, rules: dict) -> list[Issue]:
    out: list[Issue] = []
    model_ok = same_color_family(v.primary_color, sku.color)
    pixel_ok = same_color_family(detected_color, sku.color)
    if not v.matches_sku:
        out.append(Issue("WRONG_PRODUCT_OR_IMAGE", v.mismatch_reason or "Model says the image does not match the SKU row"))
    elif not model_ok and not pixel_ok:
        # Both the model and the pixels disagree with the sheet: high-confidence mapping error.
        out.append(Issue("COLOR_MISMATCH",
                         f"Sheet says {sku.color!r}; model sees {v.primary_color!r}, pixels look {detected_color!r}"))
    elif not model_ok:
        out.append(Issue("COLOR_UNCERTAIN", f"Model sees {v.primary_color!r}, sheet says {sku.color!r}; pixels agree with sheet"))
    if v.has_text_overlay and not rules["allow_text_overlay"]:
        out.append(Issue("TEXT_OVERLAY", f"Text added over the photo: {v.visible_text or 'badge/banner'}"))
    if v.has_watermark and not rules["allow_watermark"]:
        out.append(Issue("WATERMARK", "Watermark on the image"))
    if v.multiple_products and not rules["allow_multiple_products"]:
        out.append(Issue("MULTIPLE_PRODUCTS", "More than one product in the main image"))
    if v.confidence < 0.6:
        out.append(Issue("LOW_MODEL_CONFIDENCE", f"Model confidence {v.confidence:.2f}"))
    return out


def next_actions(issues: list[Issue]) -> list[str]:
    codes = {i.code for i in issues}
    acts = []
    if codes & {"WRONG_PRODUCT_OR_IMAGE", "COLOR_MISMATCH"}:
        acts.append("Fix the image-to-SKU mapping in the PIM (wrong asset linked)")
    if codes & {"LOW_RESOLUTION", "BLURRY"}:
        acts.append("Request a reshoot or the original high-res asset from the brand")
    if codes & {"TEXT_OVERLAY", "WATERMARK"}:
        acts.append("Use the clean master image, or remove the overlay with an image-edit model and re-check")
    if "MULTIPLE_PRODUCTS" in codes:
        acts.append("Move the bundle shot to a secondary image slot")
    if codes & {"COLOR_UNCERTAIN", "LOW_MODEL_CONFIDENCE"}:
        acts.append("Quick human look: model unsure")
    if any(i.code.startswith(("ALT_", "TITLE_", "BANNED", "TOO_FEW")) for i in issues):
        acts.append("Edit the generated copy before publishing")
    return acts


def process_one(sku: SKU, image_dir: Path, out_dir: Path, backend: VisionBackend, rules_by_channel: dict) -> SKUResult:
    rules = rules_by_channel.get(sku.channel) or rules_by_channel["marketplace"]
    img = image_dir / sku.image_file
    if not img.exists():
        miss = Issue("IMAGE_MISSING", f"{sku.image_file} not found")
        return SKUResult(sku, NEEDS_HUMAN, img, None, [miss], [], [], None, "unknown",
                         ["Upload the main image"])
    rep = check_image(img, rules)
    call = backend.analyze(img, sku, rules)
    v = call.result
    v_issues = vision_issues(v, sku, rep.metrics.dominant_color, rules)
    c_issues = check_copy(v.alt_text, v.seo_title, v.bullets, sku.brand, rules)
    src_claims = banned_hits(sku.title, rules["banned_claims"])
    if src_claims:
        c_issues.append(Issue("SOURCE_TITLE_CLAIM",
                              f"Sheet title uses {src_claims}; generated title drops them", fixable=True))

    blocking_image = [i for i in rep.issues]
    blocking_other = [i for i in v_issues + c_issues if not i.fixable]
    fixed = None
    if blocking_image and all(i.fixable for i in blocking_image) and not blocking_other:
        fixed = remediate(img, out_dir / "fixed" / f"{sku.sku}.jpg", rep.metrics, {i.code for i in blocking_image})
        recheck = check_image(fixed, rules)
        status = AUTO_FIXED if not recheck.issues else NEEDS_HUMAN
        if recheck.issues:
            rep.issues += [Issue("FIX_FAILED", f"After auto-fix: {[i.code for i in recheck.issues]}")]
    elif not blocking_image and not blocking_other:
        status = PASS
    else:
        status = NEEDS_HUMAN
    all_issues = rep.issues + v_issues + c_issues
    return SKUResult(sku, status, img, fixed, rep.issues, v_issues, c_issues, v, rep.metrics.dominant_color,
                     next_actions(all_issues) if status == NEEDS_HUMAN else [], call.input_tokens, call.output_tokens,
                     call.cost_usd)


@dataclass
class RunSummary:
    results: list[SKUResult]
    model: str
    cost_usd: float | None
    counts: dict


def run(sku_csv: str | Path, image_dir: str | Path, out_dir: str | Path, backend: VisionBackend,
        rules_path: str | Path, workers: int | None = None) -> RunSummary:
    skus = load_skus(sku_csv)
    rules = load_rules(rules_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    workers = workers or int(os.getenv("CATALOG_WORKERS", "4"))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(lambda s: process_one(s, Path(image_dir), out, backend, rules), skus))
    tin = sum(r.input_tokens for r in results)
    tout = sum(r.output_tokens for r in results)
    counts = {k: sum(r.status == k for r in results) for k in (PASS, AUTO_FIXED, NEEDS_HUMAN)}
    reported = [r.cost_usd for r in results if r.cost_usd is not None]
    cost = sum(reported) if reported and len(reported) == len([r for r in results if r.vision]) \
        else cost_usd(backend.model, tin, tout)
    return RunSummary(results, backend.model, cost, counts)
