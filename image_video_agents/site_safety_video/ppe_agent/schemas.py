from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class PersonSeen(BaseModel):
    box: list[int] = Field(description="[ymin, xmin, ymax, xmax] on a 0-1000 grid, whole body")
    vest: bool = Field(description="Wearing a hi-vis vest or hi-vis jacket")
    hard_hat: bool = Field(description="Wearing a hard hat or safety helmet")


class FrameReading(BaseModel):
    usable: bool = True
    people: list[PersonSeen] = Field(default_factory=list)
    forklift: Optional[list[int]] = Field(default=None, description="Forklift box, or null if none")


def reading_json_schema() -> dict:
    box = {"type": "array", "items": {"type": "integer"}, "minItems": 4, "maxItems": 4}
    person = {"type": "object", "properties": {"box": box, "vest": {"type": "boolean"},
                                               "hard_hat": {"type": "boolean"}},
              "required": ["box", "vest", "hard_hat"]}
    return {"type": "object", "properties": {
        "usable": {"type": "boolean"}, "people": {"type": "array", "items": person},
        "forklift": {"type": ["array", "null"], "items": {"type": "integer"}}},
        "required": ["usable", "people", "forklift"]}
