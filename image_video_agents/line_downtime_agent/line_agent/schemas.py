from __future__ import annotations

from pydantic import BaseModel, Field

CAUSES = ["jam", "starved", "breakdown", "planned_stop", "short_stop", "unknown"]


class StopReading(BaseModel):
    hmi_text: str = Field(default="", description="Status line shown on the HMI panel, copied as written")
    fault_code: str = Field(default="", description="Fault code shown on the HMI, like E-114, or empty")
    lamp: str = Field(default="unclear", description="Stack light lamp that is lit: red, amber, green, off or unclear")
    carton_stuck_or_tilted: bool = False
    cartons_piled_up: bool = False
    belt_empty: bool = False
    cause: str = Field(default="unknown", description="One of: " + ", ".join(CAUSES))
    note: str = Field(default="", description="One short sentence on what the frames show")


def reading_json_schema() -> dict:
    return {"type": "object", "properties": {
        "hmi_text": {"type": "string"}, "fault_code": {"type": "string"},
        "lamp": {"type": "string", "enum": ["red", "amber", "green", "off", "unclear"]},
        "carton_stuck_or_tilted": {"type": "boolean"}, "cartons_piled_up": {"type": "boolean"},
        "belt_empty": {"type": "boolean"}, "cause": {"type": "string", "enum": CAUSES}, "note": {"type": "string"}},
        "required": ["hmi_text", "fault_code", "lamp", "carton_stuck_or_tilted", "cartons_piled_up", "belt_empty",
                     "cause", "note"]}
