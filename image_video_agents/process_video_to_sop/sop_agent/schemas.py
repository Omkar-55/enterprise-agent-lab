"""Typed contracts between the model and the rest of the pipeline.

The model is asked for JSON that matches `SOPDraft`. Everything downstream
(validation, redaction, rendering, eval) works on these objects, never on raw text.
"""
from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator

_TS = re.compile(r"^(\d{1,2}):([0-5]\d)$")


def ts_to_seconds(ts: str) -> int:
    """'01:15' -> 75. Raises ValueError on bad input."""
    m = _TS.match(ts.strip())
    if not m:
        raise ValueError(f"timestamp must be MM:SS, got {ts!r}")
    return int(m.group(1)) * 60 + int(m.group(2))


def seconds_to_ts(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


class Step(BaseModel):
    step_number: int = Field(ge=1)
    timestamp: str = Field(description="MM:SS when the action happens in the video")
    action: str = Field(description="Imperative instruction, e.g. 'Click Approve'")
    ui_element: str = Field(default="", description="Button, field or menu acted on")
    input_value: str = Field(default="", description="Text typed or option chosen, empty if none")
    expected_result: str = Field(default="", description="What the user should see after the action")
    sensitive_data: bool = Field(default=False, description="True if PII or account data is visible")
    sensitive_box: list[int] = Field(
        default_factory=list,
        description="[ymin, xmin, ymax, xmax] on a 0-1000 grid around sensitive data, empty if none",
    )
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)

    @field_validator("timestamp")
    @classmethod
    def _check_ts(cls, v: str) -> str:
        ts_to_seconds(v)
        return v.strip()

    @field_validator("sensitive_box")
    @classmethod
    def _check_box(cls, v: list[int]) -> list[int]:
        if v and (len(v) != 4 or not all(0 <= x <= 1000 for x in v) or v[0] >= v[2] or v[1] >= v[3]):
            raise ValueError(f"sensitive_box must be [ymin,xmin,ymax,xmax] in 0-1000, got {v}")
        return v

    @property
    def seconds(self) -> int:
        return ts_to_seconds(self.timestamp)


class SOPDraft(BaseModel):
    title: str
    process_summary: str
    application: str = ""
    roles: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    steps: list[Step]
    open_questions: list[str] = Field(
        default_factory=list, description="Ambiguities a process owner should confirm"
    )


def draft_json_schema() -> dict:
    """A plain JSON schema for the model's structured output.

    Written by hand (not pydantic's export) so it stays inside the JSON-schema
    subset the Gemini API enforces: no $defs, no anyOf.
    """
    step = {
        "type": "object",
        "properties": {
            "step_number": {"type": "integer"},
            "timestamp": {"type": "string", "description": "MM:SS"},
            "action": {"type": "string"},
            "ui_element": {"type": "string"},
            "input_value": {"type": "string"},
            "expected_result": {"type": "string"},
            "sensitive_data": {"type": "boolean"},
            "sensitive_box": {"type": "array", "items": {"type": "integer"}, "maxItems": 4},
            "confidence": {"type": "number"},
        },
        "required": ["step_number", "timestamp", "action", "expected_result", "sensitive_data", "confidence"],
    }
    return {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "process_summary": {"type": "string"},
            "application": {"type": "string"},
            "roles": {"type": "array", "items": {"type": "string"}},
            "prerequisites": {"type": "array", "items": {"type": "string"}},
            "steps": {"type": "array", "items": step, "maxItems": 60},
            "open_questions": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["title", "process_summary", "steps"],
    }
