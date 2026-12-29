from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

KINDS = ["heading", "text", "label", "placeholder", "link", "button", "input", "error", "image", "icon"]


class Element(BaseModel):
    id: int
    kind: Literal["heading", "text", "label", "placeholder", "link", "button", "input", "error", "image", "icon"]
    label: str = Field(default="", description="Visible text, empty if none")
    box: list[int] = Field(description="[ymin, xmin, ymax, xmax] on a 0-1000 grid")
    has_visible_label: bool = Field(default=True, description="Inputs: is there a visible label outside the field?")
    icon_only: bool = Field(default=False, description="Buttons: icon with no visible text")
    state_by_color_only: bool = Field(default=False, description="Error/selected state shown only by colour")


class ScreenReading(BaseModel):
    screen: str = ""
    elements: list[Element]


def reading_json_schema() -> dict:
    s, b, i = {"type": "string"}, {"type": "boolean"}, {"type": "integer"}
    el = {"type": "object", "properties": {
        "id": i, "kind": {"type": "string", "enum": KINDS}, "label": s,
        "box": {"type": "array", "items": i, "maxItems": 4},
        "has_visible_label": b, "icon_only": b, "state_by_color_only": b},
        "required": ["id", "kind", "label", "box", "has_visible_label", "icon_only", "state_by_color_only"]}
    return {"type": "object", "properties": {"screen": s, "elements": {"type": "array", "items": el, "maxItems": 120}},
            "required": ["screen", "elements"]}
