from __future__ import annotations

from pydantic import BaseModel, Field


class SlideReading(BaseModel):
    title: str = ""
    is_section_divider: bool = Field(default=False, description="A full-colour slide that only names a section")
    markings: list[str] = Field(default_factory=list, description="Any classification text on the slide, verbatim "
                                "(e.g. INTERNAL ONLY, CONFIDENTIAL, DRAFT), from bands, footers, stamps or watermarks")
    footer: str = ""


class OverlayReading(BaseModel):
    kind: str = Field(default="other", description="notification, chat, email, other")
    sender: str = ""
    text: str = ""
    personal_or_internal: bool = Field(default=True, description="True if it shows a person's name, a private message "
                                       "or internal business information")


def slide_schema() -> dict:
    return {"type": "object", "properties": {"title": {"type": "string"}, "is_section_divider": {"type": "boolean"},
            "markings": {"type": "array", "items": {"type": "string"}}, "footer": {"type": "string"}},
            "required": ["title", "is_section_divider", "markings", "footer"]}


def overlay_schema() -> dict:
    return {"type": "object", "properties": {"kind": {"type": "string", "enum": ["notification", "chat", "email", "other"]},
            "sender": {"type": "string"}, "text": {"type": "string"}, "personal_or_internal": {"type": "boolean"}},
            "required": ["kind", "sender", "text", "personal_or_internal"]}
