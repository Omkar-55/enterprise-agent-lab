from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

MARKS = ["lithium_battery", "fragile", "this_way_up", "flammable"]


class LabelReading(BaseModel):
    readable: bool = Field(description="False if the label is too blurred, smudged or covered to read")
    label_condition: Literal["good", "damaged", "smudged", "partly_covered"] = "good"
    carrier: str = ""
    tracking_number: str = Field(default="", description="Exactly as printed under the barcode")
    ship_to_name: str = ""
    ship_to_street: str = ""
    ship_to_city: str = ""
    ship_to_pincode: str = ""
    order_ref: str = ""
    weight_kg: Optional[float] = None
    marks: list[Literal["lithium_battery", "fragile", "this_way_up", "flammable"]] = Field(default_factory=list)
    confidence: float = Field(default=0.8, ge=0, le=1)


def reading_json_schema() -> dict:
    s = {"type": "string"}
    return {"type": "object", "properties": {
        "readable": {"type": "boolean"},
        "label_condition": {"type": "string", "enum": ["good", "damaged", "smudged", "partly_covered"]},
        "carrier": s, "tracking_number": s, "ship_to_name": s, "ship_to_street": s, "ship_to_city": s,
        "ship_to_pincode": s, "order_ref": s, "weight_kg": {"type": ["number", "null"]},
        "marks": {"type": "array", "items": {"type": "string", "enum": MARKS}},
        "confidence": {"type": "number"}},
        "required": ["readable", "label_condition", "carrier", "tracking_number", "ship_to_name", "ship_to_street",
                     "ship_to_city", "ship_to_pincode", "order_ref", "weight_kg", "marks", "confidence"]}
