from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class Note(BaseModel):
    column: str = Field(description="Column heading the note sits under")
    text: str = Field(description="The note's text, exactly as written, without the owner and date")
    owner_text: str = Field(default="", description="Owner as written (initials, first name), or empty")
    due_text: str = Field(default="", description="Due date as written ('Fri', '9 Jan', 'next week'), or empty")
    x: Optional[float] = Field(default=None, ge=0, le=1, description="Rough centre, fraction of image width")
    y: Optional[float] = Field(default=None, ge=0, le=1, description="Rough centre, fraction of image height")


class BoardReading(BaseModel):
    readable: bool = True
    columns: list[str] = Field(default_factory=list)
    notes: list[Note] = Field(default_factory=list)
    confidence: float = Field(default=0.8, ge=0, le=1)


def reading_json_schema() -> dict:
    s, n = {"type": "string"}, {"type": ["number", "null"]}
    note = {"type": "object", "properties": {"column": s, "text": s, "owner_text": s, "due_text": s, "x": n, "y": n},
            "required": ["column", "text", "owner_text", "due_text", "x", "y"]}
    return {"type": "object", "properties": {
        "readable": {"type": "boolean"}, "columns": {"type": "array", "items": s},
        "notes": {"type": "array", "items": note}, "confidence": {"type": "number"}},
        "required": ["readable", "columns", "notes", "confidence"]}
