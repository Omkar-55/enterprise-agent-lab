from __future__ import annotations

from pydantic import BaseModel, Field

FIELDS = ["product_name", "net_quantity", "ingredients", "allergen_statement", "best_before", "manufacturer",
          "licence_no"]


class TextField(BaseModel):
    field: str = Field(description=f"One of: {', '.join(FIELDS)}")
    text: str = Field(description="Exactly as printed")
    box: list[int] = Field(description="[ymin, xmin, ymax, xmax] on a 0-1000 grid")


class NutritionRow(BaseModel):
    name: str
    value: str


class ArtworkReading(BaseModel):
    readable: bool = True
    fields: list[TextField] = Field(default_factory=list)
    ingredients_bold_words: list[str] = Field(default_factory=list,
                                              description="Words printed in bold inside the ingredients list")
    nutrition: list[NutritionRow] = Field(default_factory=list)
    nutrition_box: list[int] | None = None
    symbols: list[str] = Field(default_factory=list, description="e.g. veg_mark, nonveg_mark, recycle")
    barcode_digits: str = Field(default="", description="Digits printed under the barcode")
    barcode_box: list[int] | None = None


def reading_json_schema() -> dict:
    s = {"type": "string"}
    box = {"type": "array", "items": {"type": "integer"}}
    return {"type": "object", "properties": {
        "readable": {"type": "boolean"},
        "fields": {"type": "array", "items": {"type": "object", "properties": {
            "field": {"type": "string", "enum": FIELDS}, "text": s, "box": box}, "required": ["field", "text", "box"]}},
        "ingredients_bold_words": {"type": "array", "items": s},
        "nutrition": {"type": "array", "items": {"type": "object", "properties": {"name": s, "value": s},
                                                 "required": ["name", "value"]}},
        "nutrition_box": {"type": ["array", "null"], "items": {"type": "integer"}},
        "symbols": {"type": "array", "items": s}, "barcode_digits": s,
        "barcode_box": {"type": ["array", "null"], "items": {"type": "integer"}}},
        "required": ["readable", "fields", "ingredients_bold_words", "nutrition", "nutrition_box", "symbols",
                     "barcode_digits", "barcode_box"]}
