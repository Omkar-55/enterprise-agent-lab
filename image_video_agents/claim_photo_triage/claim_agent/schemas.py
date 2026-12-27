from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

PARTS = ["front_bumper", "rear_bumper", "front_door", "rear_door", "headlamp", "tail_lamp", "wheel"]


class DamagedPart(BaseModel):
    part: str = Field(description=f"One of: {', '.join(PARTS)}")
    severity: Literal["minor", "moderate", "severe"]
    evidence: str = Field(description="What in the photo shows it, in a few words")


class PhotoAssessment(BaseModel):
    usable: bool = Field(description="False if too dark, blurred, too far or not a vehicle")
    quality_issue: str = ""
    vehicle_color: str
    vehicle_type: str
    damaged_parts: list[DamagedPart] = Field(default_factory=list)
    signs_of_screen_or_print: bool = Field(default=False, description="Photo of a screen or a printed photo")
    confidence: float = Field(default=0.8, ge=0, le=1)


def assessment_json_schema() -> dict:
    s, b, n = {"type": "string"}, {"type": "boolean"}, {"type": "number"}
    part = {"type": "object", "properties": {
        "part": {"type": "string", "enum": PARTS},
        "severity": {"type": "string", "enum": ["minor", "moderate", "severe"]}, "evidence": s},
        "required": ["part", "severity", "evidence"]}
    return {"type": "object", "properties": {
        "usable": b, "quality_issue": s, "vehicle_color": s, "vehicle_type": s,
        "damaged_parts": {"type": "array", "items": part, "maxItems": 10},
        "signs_of_screen_or_print": b, "confidence": n},
        "required": ["usable", "quality_issue", "vehicle_color", "vehicle_type", "damaged_parts",
                     "signs_of_screen_or_print", "confidence"]}
