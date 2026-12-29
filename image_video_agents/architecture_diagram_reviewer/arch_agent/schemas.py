from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

NODE_TYPES = ["user", "web", "gateway", "auth", "load_balancer", "service", "database", "cache", "queue", "storage",
              "llm", "guardrail", "monitoring", "external", "other"]
NodeType = Literal["user", "web", "gateway", "auth", "load_balancer", "service", "database", "cache", "queue",
                   "storage", "llm", "guardrail", "monitoring", "external", "other"]


class Node(BaseModel):
    id: str = Field(description="Short id, e.g. n1")
    label: str = Field(description="Text in the box, exactly")
    type: NodeType
    zone: str = Field(default="", description="Name of the boundary/zone box it sits in, e.g. 'Public', 'Private VPC'")
    replicas: int = Field(default=1, ge=1, description="Instances shown, e.g. 'x3' -> 3")
    holds_pii: bool = Field(default=False, description="Labelled as holding customer or personal data")


class Edge(BaseModel):
    source: str
    target: str
    label: str = Field(default="", description="Protocol or data on the arrow, e.g. 'HTTPS', 'SQL', 'customer data'")


class Diagram(BaseModel):
    title: str = ""
    nodes: list[Node]
    edges: list[Edge]
    public_zones: list[str] = Field(default_factory=list, description="Zones that face the internet")


def diagram_json_schema() -> dict:
    s, b, i = {"type": "string"}, {"type": "boolean"}, {"type": "integer"}
    node = {"type": "object", "properties": {"id": s, "label": s, "type": {"type": "string", "enum": NODE_TYPES},
                                             "zone": s, "replicas": i, "holds_pii": b},
            "required": ["id", "label", "type", "zone", "replicas", "holds_pii"]}
    edge = {"type": "object", "properties": {"source": s, "target": s, "label": s},
            "required": ["source", "target", "label"]}
    return {"type": "object", "properties": {
        "title": s, "nodes": {"type": "array", "items": node, "maxItems": 60},
        "edges": {"type": "array", "items": edge, "maxItems": 120},
        "public_zones": {"type": "array", "items": s}},
        "required": ["title", "nodes", "edges", "public_zones"]}
