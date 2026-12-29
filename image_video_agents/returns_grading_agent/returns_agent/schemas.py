from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

DEFECT_TYPES = ["scratch", "dent", "stain", "crack", "tear", "missing_part", "broken", "used_wear"]


class Defect(BaseModel):
    type: Literal["scratch", "dent", "stain", "crack", "tear", "missing_part", "broken", "used_wear"]
    severity: Literal["minor", "major"]
    location: str = Field(description="Where on the item, in a few words")


class ReturnAssessment(BaseModel):
    usable: bool = Field(description="False if too dark, blurred or the item is not visible")
    item_seen: str = Field(description="What item the photo shows, in a few words")
    item_matches_order: bool = Field(description="True if the photo shows the ordered product")
    defects: list[Defect] = Field(default_factory=list)
    tags_attached: bool = False
    packaging: Literal["none", "opened", "sealed"] = "none"
    looks_like_stock_or_screenshot: bool = Field(
        default=False, description="Studio product shot, catalog image or screenshot rather than a photo at home")
    confidence: float = Field(default=0.8, ge=0, le=1)


def assessment_json_schema() -> dict:
    s, b, n = {"type": "string"}, {"type": "boolean"}, {"type": "number"}
    defect = {"type": "object", "properties": {
        "type": {"type": "string", "enum": DEFECT_TYPES},
        "severity": {"type": "string", "enum": ["minor", "major"]}, "location": s},
        "required": ["type", "severity", "location"]}
    return {"type": "object", "properties": {
        "usable": b, "item_seen": s, "item_matches_order": b,
        "defects": {"type": "array", "items": defect, "maxItems": 12},
        "tags_attached": b, "packaging": {"type": "string", "enum": ["none", "opened", "sealed"]},
        "looks_like_stock_or_screenshot": b, "confidence": n},
        "required": ["usable", "item_seen", "item_matches_order", "defects", "tags_attached", "packaging",
                     "looks_like_stock_or_screenshot", "confidence"]}
