from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field


@dataclass
class SKU:
    sku: str
    title: str
    brand: str
    category: str
    color: str
    material: str
    channel: str
    image_file: str


def load_skus(csv_path: str | Path) -> list[SKU]:
    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    required = {"sku", "title", "brand", "category", "color", "material", "channel", "image_file"}
    missing = required - set(rows[0].keys() if rows else [])
    if missing:
        raise ValueError(f"SKU sheet is missing columns: {sorted(missing)}")
    return [SKU(**{k: (r.get(k) or "").strip() for k in required}) for r in rows]


class VisionResult(BaseModel):
    """What the vision model reports about one product image."""
    product_type: str = Field(description="Generic product type seen, e.g. 'coffee mug'")
    primary_color: str = Field(description="Main color of the product itself, one or two words")
    matches_sku: bool = Field(description="Does the image show the product described in the SKU row?")
    mismatch_reason: str = Field(default="", description="Why not, empty if it matches")
    visible_text: list[str] = Field(default_factory=list, description="Any text rendered on the image (not on the product)")
    has_text_overlay: bool = Field(default=False, description="Promo badges, prices, banners added over the photo")
    has_watermark: bool = False
    multiple_products: bool = False
    is_lifestyle_shot: bool = False
    alt_text: str = Field(description="Accessible alt text, factual, under 125 characters")
    seo_title: str = Field(description="Marketplace title: brand + product + key attribute, no promo claims")
    bullets: list[str] = Field(default_factory=list, description="3 short factual feature bullets")
    confidence: float = Field(default=0.8, ge=0, le=1)


def vision_json_schema() -> dict:
    s = {"type": "string"}
    b = {"type": "boolean"}
    return {
        "type": "object",
        "properties": {
            "product_type": s, "primary_color": s, "matches_sku": b, "mismatch_reason": s,
            "visible_text": {"type": "array", "items": s},
            "has_text_overlay": b, "has_watermark": b, "multiple_products": b, "is_lifestyle_shot": b,
            "alt_text": s, "seo_title": s,
            "bullets": {"type": "array", "items": s, "maxItems": 5},
            "confidence": {"type": "number"},
        },
        "required": ["product_type", "primary_color", "matches_sku", "has_text_overlay", "has_watermark",
                     "multiple_products", "alt_text", "seo_title", "bullets", "confidence"],
    }
