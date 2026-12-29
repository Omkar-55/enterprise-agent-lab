from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class OnScreenText(BaseModel):
    text: str
    kind: Literal["headline", "claim", "footnote", "disclaimer", "other"] = "other"
    box: list[int] = Field(default_factory=list, description="[ymin, xmin, ymax, xmax] on a 0-1000 grid")
    line_height: float = Field(default=0, description="Height of one line of this text on the 0-1000 grid")


class FrameReading(BaseModel):
    t_s: float = Field(description="Timestamp of the frame in seconds, as labelled")
    texts: list[OnScreenText] = Field(default_factory=list)
    logo_visible: bool = False
    logo_box: list[int] = Field(default_factory=list)


class AdReading(BaseModel):
    frames: list[FrameReading]
    product: str = ""
    confidence: float = Field(default=0.8, ge=0, le=1)


def reading_json_schema() -> dict:
    s, n, b = {"type": "string"}, {"type": "number"}, {"type": "boolean"}
    box = {"type": "array", "items": {"type": "integer"}, "maxItems": 4}
    text = {"type": "object", "properties": {
        "text": s, "kind": {"type": "string", "enum": ["headline", "claim", "footnote", "disclaimer", "other"]},
        "box": box, "line_height": n}, "required": ["text", "kind", "box", "line_height"]}
    frame = {"type": "object", "properties": {
        "t_s": n, "texts": {"type": "array", "items": text}, "logo_visible": b, "logo_box": box},
        "required": ["t_s", "texts", "logo_visible", "logo_box"]}
    return {"type": "object", "properties": {
        "frames": {"type": "array", "items": frame, "maxItems": 80}, "product": s, "confidence": n},
        "required": ["frames", "product", "confidence"]}
