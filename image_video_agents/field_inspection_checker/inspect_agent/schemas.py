from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

SHOTS = ["old_meter_reading", "new_meter_serial", "seal_installed", "site_wide", "other"]


class PhotoReading(BaseModel):
    shot_type: Literal["old_meter_reading", "new_meter_serial", "seal_installed", "site_wide", "other"]
    legible: bool = Field(description="Can the key detail of this shot be read with confidence?")
    meter_reading_kwh: float | None = Field(default=None, description="Display value, only for old_meter_reading")
    serial: str = Field(default="", description="Serial exactly as printed, only for new_meter_serial")
    seal_present: bool = Field(default=False, description="A tamper seal is fitted, only for seal_installed")
    site_id: str = Field(default="", description="Site ID on the board, only for site_wide")
    note: str = ""
    confidence: float = Field(default=0.8, ge=0, le=1)


def reading_json_schema() -> dict:
    s, b, n = {"type": "string"}, {"type": "boolean"}, {"type": "number"}
    return {"type": "object", "properties": {
        "shot_type": {"type": "string", "enum": SHOTS}, "legible": b,
        "meter_reading_kwh": {"type": ["number", "null"]}, "serial": s, "seal_present": b, "site_id": s,
        "note": s, "confidence": n},
        "required": ["shot_type", "legible", "meter_reading_kwh", "serial", "seal_present", "site_id", "note",
                     "confidence"]}
