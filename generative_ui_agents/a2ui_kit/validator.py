"""Guardrail: validate every A2UI message with Google's official `a2ui-core`.

Generative UI means a model is (directly or indirectly) writing UI. Before any
of it reaches a browser we run it through the reference A2UI Python library in
STRICT mode: unknown components, bad enum values, dangling child ids, orphan
components and malformed bindings are all rejected.

The validator keeps one ``MessageProcessor`` per conversation so incremental
messages (``updateComponents`` / ``updateDataModel``) are checked against the
surface state they apply to, exactly like a renderer would.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from a2ui.core.basic_catalog import BasicCatalog
from a2ui.core.catalog import Catalog
from a2ui.core.processing.message_processor import MessageProcessor, MessageProcessorOptions
from a2ui.core.validation import STRICT_VALIDATION

CATALOG_DIR = Path(__file__).parent / "catalogs"


class A2uiValidationFailed(Exception):
    def __init__(self, errors: list[dict]):
        self.errors = errors
        super().__init__("; ".join(e.get("error", {}).get("message", str(e)) for e in errors))


@lru_cache(maxsize=1)
def _extra_catalog_docs() -> tuple[dict, ...]:
    return tuple(
        json.loads((CATALOG_DIR / name).read_text(encoding="utf-8"))
        for name in ("vegachart_v1.catalog.json", "insights_v1.catalog.json", "lending_v1.catalog.json")
    )


def catalogs() -> list[Any]:
    return [BasicCatalog("1.0")] + [Catalog.from_json(doc) for doc in _extra_catalog_docs()]


def catalog_instructions() -> str:
    """Catalog docs an LLM needs when it writes A2UI directly (freeform mode)."""
    basic = json.loads(json.dumps(BasicCatalog("1.0").to_json()))
    parts = [basic.get("instructions", "")]
    for name, comp in basic.get("components", {}).items():
        props = sorted(_props(comp))
        parts.append(f"- {name}: properties {props}")
    for doc in _extra_catalog_docs():
        parts.append(f"\nCatalog {doc['catalogId']} (set \"@catalogId\" on these components):")
        parts.append(doc.get("instructions", doc.get("description", "")))
        for name, comp in doc["components"].items():
            parts.append(f"- {name}: properties {sorted(_props(comp))}")
    return "\n".join(parts)


def _props(schema: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(schema, dict):
        if isinstance(schema.get("properties"), dict):
            found.update(k for k in schema["properties"] if k != "component")
        for v in schema.values():
            found |= _props(v)
    elif isinstance(schema, list):
        for v in schema:
            found |= _props(v)
    return found


class SurfaceValidator:
    """Stateful validator: feed it every message you are about to send."""

    def __init__(self) -> None:
        # Messages already accepted. Each check replays them on a fresh
        # processor, so a rejected batch never leaves half-applied state.
        self._history: list[dict] = []

    def check(self, messages: list[dict]) -> list[dict]:
        """Return A2UI error messages ([] when valid). State advances only if valid."""
        if not messages:
            return []
        scratch = MessageProcessor(
            catalogs(), options=MessageProcessorOptions(validation_config=STRICT_VALIDATION)
        )
        replay = self._history + messages
        errors = scratch.process_messages_with_errors(replay)
        if not errors:
            self._history = replay
        return errors

    def validate(self, messages: list[dict]) -> list[dict]:
        errors = self.check(messages)
        if errors:
            raise A2uiValidationFailed(errors)
        return messages

    def forget_surface(self, surface_id: str) -> None:
        self._history = [m for m in self._history if _surface_of(m) != surface_id]


def _surface_of(msg: dict) -> str | None:
    for body in msg.values():
        if isinstance(body, dict) and "surfaceId" in body:
            return body["surfaceId"]
    return None
