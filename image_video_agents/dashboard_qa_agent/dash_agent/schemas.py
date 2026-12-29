from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class Kpi(BaseModel):
    name: str
    value_text: str = Field(description="Exactly as shown, with currency, units and separators")


class Bar(BaseModel):
    label: str = Field(description="Category label under the bar")
    value_text: str = Field(description="Data label shown on the bar, exactly as shown; empty if none")


class Chart(BaseModel):
    title: str
    y_axis_min: Optional[float] = Field(default=None, description="Lowest value on the y axis")
    y_axis_max: Optional[float] = None
    bars: list[Bar] = Field(default_factory=list, description="Left to right")


class DashboardReading(BaseModel):
    readable: bool = True
    title: str = ""
    period_text: str = Field(default="", description="Reporting period exactly as shown")
    refreshed_text: str = Field(default="", description="Data refresh time or footnote, exactly as shown")
    kpis: list[Kpi] = Field(default_factory=list)
    charts: list[Chart] = Field(default_factory=list)
    confidence: float = Field(default=0.8, ge=0, le=1)


def reading_json_schema() -> dict:
    s, n = {"type": "string"}, {"type": ["number", "null"]}
    kpi = {"type": "object", "properties": {"name": s, "value_text": s}, "required": ["name", "value_text"]}
    bar = {"type": "object", "properties": {"label": s, "value_text": s}, "required": ["label", "value_text"]}
    chart = {"type": "object", "properties": {"title": s, "y_axis_min": n, "y_axis_max": n,
                                              "bars": {"type": "array", "items": bar}},
             "required": ["title", "y_axis_min", "y_axis_max", "bars"]}
    return {"type": "object", "properties": {
        "readable": {"type": "boolean"}, "title": s, "period_text": s, "refreshed_text": s,
        "kpis": {"type": "array", "items": kpi}, "charts": {"type": "array", "items": chart},
        "confidence": {"type": "number"}},
        "required": ["readable", "title", "period_text", "refreshed_text", "kpis", "charts", "confidence"]}
