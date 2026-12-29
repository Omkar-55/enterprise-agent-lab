"""Read a planner's instruction ("go to 98% and keep the ghee spike in").

The result can only touch settings that exist: a service level from the
allowed list, and spike handling for products in the catalog. Anything else
is ignored.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from a2ui_kit.llm import LLM
from inventory import Z


@dataclass
class Instruction:
    service_level: int | None = None
    include_spike: list[str] = field(default_factory=list)  # SKU ids
    exclude_spike: list[str] = field(default_factory=list)
    source: str = "rules"


def _match_skus(text: str, catalog: dict) -> list[str]:
    t = text.lower()
    out = []
    for sid, s in catalog.items():
        words = [w for w in re.findall(r"[a-z]+", s.name.lower()) if len(w) > 3 and w not in {"pack", "whole"}]
        if sid.lower() in t or any(re.search(rf"\b{w}\b", t) for w in words[:2]):
            out.append(sid)
    return out


def rule_instruction(text: str, catalog: dict) -> Instruction:
    t = text.lower()
    i = Instruction()
    if (m := re.search(r"(\d{2})\s*%", t)) and int(m.group(1)) in Z:
        i.service_level = int(m.group(1))
    if "spike" in t or "promo" in t:
        skus = _match_skus(text, catalog)
        if re.search(r"\b(ignore|exclude|drop|leave out|remove)\b", t):
            i.exclude_spike = skus
        elif re.search(r"\b(keep|include|use|count)\b", t):
            i.include_spike = skus
    return i


SCHEMA = {
    "type": "object",
    "properties": {
        "service_level": {"type": ["integer", "null"], "enum": [*Z, None]},
        "include_spike": {"type": "array", "items": {"type": "string"}},
        "exclude_spike": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["service_level", "include_spike", "exclude_spike"],
    "additionalProperties": False,
}


def llm_instruction(llm: LLM, text: str, catalog: dict) -> Instruction:
    products = "; ".join(f"{sid} = {s.name}" for sid, s in catalog.items())
    system = ("A supply planner gives an instruction about next week's replenishment plan. Return the service level "
              f"if they set one (allowed: {', '.join(map(str, Z))}), and product codes whose recent demand spike "
              f"should be included in or excluded from the forecast. Products: {products}.")
    raw = llm.complete_json(system, text, SCHEMA)
    sl = raw.get("service_level")
    return Instruction(
        service_level=sl if sl in Z and str(sl) in text else None,
        include_spike=[x for x in raw.get("include_spike") or [] if x in catalog],
        exclude_spike=[x for x in raw.get("exclude_spike") or [] if x in catalog],
        source="model",
    )
