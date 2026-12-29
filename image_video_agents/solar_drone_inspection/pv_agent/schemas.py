from __future__ import annotations

from pydantic import BaseModel, Field

KINDS = ["hot_cell", "bypass_diode", "panel_offline", "string_offline", "soiling_or_shadow", "reflection", "none"]


class HudReading(BaseModel):
    irradiance_w_m2: int | None = Field(default=None, description="Irradiance shown on the HUD, W/m2")
    wind_m_s: float | None = None
    height_m: float | None = None
    scale_min_c: float | None = None
    scale_max_c: float | None = None


class AnomalyReading(BaseModel):
    kind: str = Field(default="none", description="One of: " + ", ".join(KINDS))
    note: str = Field(default="", description="One short sentence on the pattern you see")


def hud_schema() -> dict:
    num = {"type": ["number", "null"]}
    return {"type": "object", "properties": {"irradiance_w_m2": {"type": ["integer", "null"]}, "wind_m_s": num,
            "height_m": num, "scale_min_c": num, "scale_max_c": num},
            "required": ["irradiance_w_m2", "wind_m_s", "height_m", "scale_min_c", "scale_max_c"]}


def anomaly_schema() -> dict:
    return {"type": "object", "properties": {"kind": {"type": "string", "enum": KINDS}, "note": {"type": "string"}},
            "required": ["kind", "note"]}
