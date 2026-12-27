from __future__ import annotations

from pydantic import BaseModel, Field


class ObservedProduct(BaseModel):
    sku: str = Field(description="Planogram SKU if the product matches one, else empty")
    name: str = Field(description="Product name as read from the pack")
    brand: str
    facings: int = Field(ge=0, description="Number of front-facing units side by side")


class PriceTag(BaseModel):
    sku: str = Field(description="Planogram SKU the tag sits under, else empty")
    price: float = Field(description="Price printed on the tag")


class ShelfObservation(BaseModel):
    shelf: int = Field(ge=1, description="1 = top shelf")
    products: list[ObservedProduct] = Field(default_factory=list, description="Left to right")
    price_tags: list[PriceTag] = Field(default_factory=list)
    empty_spaces: int = Field(default=0, ge=0, description="Number of visible empty gaps on this shelf")


class ShelfReading(BaseModel):
    usable: bool = Field(description="False if the photo is too dark, blurred, angled or blocked to audit")
    quality_issue: str = ""
    shelves: list[ShelfObservation]
    confidence: float = Field(default=0.8, ge=0, le=1)


def reading_json_schema() -> dict:
    s, i, n, b = {"type": "string"}, {"type": "integer"}, {"type": "number"}, {"type": "boolean"}
    product = {"type": "object", "properties": {"sku": s, "name": s, "brand": s, "facings": i},
               "required": ["sku", "name", "brand", "facings"]}
    tag = {"type": "object", "properties": {"sku": s, "price": n}, "required": ["sku", "price"]}
    shelf = {"type": "object", "properties": {
        "shelf": i, "products": {"type": "array", "items": product},
        "price_tags": {"type": "array", "items": tag}, "empty_spaces": i},
        "required": ["shelf", "products", "price_tags", "empty_spaces"]}
    return {"type": "object", "properties": {
        "usable": b, "quality_issue": s, "shelves": {"type": "array", "items": shelf, "maxItems": 12},
        "confidence": n}, "required": ["usable", "quality_issue", "shelves", "confidence"]}
