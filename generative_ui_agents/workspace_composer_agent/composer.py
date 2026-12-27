"""The model writes the UI. Three gates decide whether anyone sees it.

    draft ──► 1. a2ui-core STRICT validation (catalog, enums, ids, reachability)
          ──► 2. binding lint (every absolute @path exists in the data model)
          ──► 3. action allow-list (buttons may only fire approved events)
    fail  ──► repair: the exact errors go back to the model (up to MAX_REPAIRS)
    still failing ──► safe fallback layout

Each attempt is recorded so the UI can show the trail, and so `eval_layouts.py`
can measure first-pass and after-repair validity per model.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.validator import SurfaceValidator, catalog_instructions

from datasets import ACTIONS, describe

MAX_REPAIRS = 2
RECORDED = json.loads((Path(__file__).with_name("recorded_drafts.json")).read_text(encoding="utf-8"))
INPUT_PREFIX = "/form/"  # inputs may bind to new paths under /form/

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "description": "Short name for this workspace."},
        "components_json": {"type": "string", "description": "JSON array of A2UI v1.0 components; one has id 'root'."},
    },
    "required": ["title", "components_json"],
    "additionalProperties": False,
}


@dataclass
class Attempt:
    number: int
    ok: bool
    errors: list[str] = field(default_factory=list)
    components: int = 0


@dataclass
class Composition:
    title: str
    messages: list[dict]
    attempts: list[Attempt]
    source: str  # llm | recorded | fallback

    @property
    def first_pass(self) -> bool:
        return bool(self.attempts) and self.attempts[0].ok

    @property
    def valid(self) -> bool:
        return any(a.ok for a in self.attempts)


def system_prompt() -> str:
    return (
        "You design operations screens as A2UI v1.0 components. Return JSON with 'title' and 'components_json', "
        "a JSON array (as a string) of flat components that reference children by id. Rules:\n"
        "- Exactly one component has id 'root'. Every component must be reachable from root. No unused components.\n"
        "- Bind data with {\"@path\": \"/data/...\"} to the datasets below. Never type numbers or names from the data "
        "into the UI. For lists use DataTable with rows bound to the list, or List with a template and relative paths.\n"
        "- Charts: a VegaChart's spec must be bound to a ready-made spec under /data/charts/ "
        "(for example {\"@path\": \"/data/charts/orders_by_hour\"}). Don't write Vega-Lite yourself.\n"
        "- Buttons: action.event.name must be one of the allowed actions. Button child is a Text id.\n"
        "- Inputs bind under /form/.\n\n"
        "Datasets:\n" + describe() + "\n\nCatalogs:\n" + catalog_instructions()
    )


def compose(request: str, llm: LLM, data: dict, surface_id: str, validator: SurfaceValidator,
            intent_hint: Callable[[str], str] | None = None) -> Composition:
    attempts: list[Attempt] = []
    if llm.is_mock:
        key = (intent_hint or recorded_key)(request)
        drafts = RECORDED[key]["drafts"]
        title = RECORDED[key]["title"]
        for i, comps in enumerate(drafts, start=1):
            msgs = _wrap(surface_id, comps, data)
            errors = check(msgs, data, validator)
            attempts.append(Attempt(i, not errors, errors, len(comps)))
            if not errors:
                return Composition(title, msgs, attempts, "recorded")
        return Composition(title, _fallback(surface_id, data), attempts, "fallback")

    feedback = ""
    title = "Workspace"
    for i in range(1, MAX_REPAIRS + 2):
        try:
            raw = llm.complete_json(system_prompt(), request + feedback, OUTPUT_SCHEMA)
            title = str(raw.get("title") or title)[:60]
            comps = json.loads(raw["components_json"])
            if not isinstance(comps, list):
                raise ValueError("components_json must be a JSON array")
        except (LLMError, ValueError, KeyError, TypeError) as exc:
            attempts.append(Attempt(i, False, [f"Could not read the draft: {exc}"]))
            feedback = f"\n\nYour previous reply could not be parsed ({exc}). Return valid JSON."
            continue
        msgs = _wrap(surface_id, comps, data)
        errors = check(msgs, data, validator)
        attempts.append(Attempt(i, not errors, errors, len(comps)))
        if not errors:
            return Composition(title, msgs, attempts, "llm")
        feedback = ("\n\nYour previous draft was rejected. Fix exactly these problems and return the whole array "
                    "again:\n- " + "\n- ".join(errors[:8]))
    return Composition(title, _fallback(surface_id, data), attempts, "fallback")


def check(msgs: list[dict], data: dict, validator: SurfaceValidator) -> list[str]:
    probe = SurfaceValidator()
    probe._history = list(validator._history)  # dry run against current state
    errors = [e["error"]["message"] for e in probe.check(msgs)]
    comps = msgs[-1]["createSurface"]["components"]
    errors += lint_bindings(comps, data)
    errors += lint_actions(comps)
    return errors


def lint_bindings(comps: list[dict], data: dict) -> list[str]:
    errors: list[str] = []
    model = {"data": data}

    def exists(p: str) -> bool:
        cur = model
        for part in p.strip("/").split("/"):
            if isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
                cur = cur[int(part)]
            elif isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                return False
        return True

    def walk(node, cid):
        if isinstance(node, dict):
            p = node.get("@path")
            if isinstance(p, str) and p.startswith("/") and not p.startswith(INPUT_PREFIX) and not exists(p):
                errors.append(f"Component '{cid}' binds to {p}, which is not in the data model.")
            for v in node.values():
                walk(v, cid)
        elif isinstance(node, list):
            for v in node:
                walk(v, cid)

    for c in comps:
        if isinstance(c, dict):
            walk({k: v for k, v in c.items() if k != "id"}, c.get("id", "?"))
            tpl = c.get("children")
            if isinstance(tpl, dict) and isinstance(tpl.get("path"), str) and tpl["path"].startswith("/") \
                    and not exists(tpl["path"]):
                errors.append(f"List '{c.get('id')}' repeats over {tpl['path']}, which is not in the data model.")
    return errors


def lint_actions(comps: list[dict]) -> list[str]:
    errors = []
    for c in comps:
        if not isinstance(c, dict):
            continue
        ev = ((c.get("action") or {}).get("event") or {}) if isinstance(c.get("action"), dict) else {}
        if "functionCall" in (c.get("action") or {}):
            errors.append(f"Component '{c.get('id')}' uses a function-call action; only approved events are allowed.")
        name = ev.get("name")
        if name and name not in ACTIONS:
            errors.append(f"Component '{c.get('id')}' fires '{name}', which is not an allowed action "
                          f"({', '.join(ACTIONS)}).")
    return errors


def _wrap(sid: str, comps: list[dict], data: dict) -> list[dict]:
    return [b.create_surface(sid, comps, {"data": data, "form": {}})]


def _fallback(sid: str, data: dict) -> list[dict]:
    comps = [
        b.card("root", "body"),
        b.column("body", ["t", "kpis", "esc"]),
        b.text("t", "## Operations overview (safe default)"),
        b.row("kpis", ["k1", "k2", "k3"]),
        b.kpi_tile("k1", "Orders today", b.path("/data/kpis/orders_label")),
        b.kpi_tile("k2", "On time", b.path("/data/kpis/on_time_label")),
        b.kpi_tile("k3", "Open escalations", b.path("/data/kpis/escalations_label")),
        b.data_table("esc", [{"key": "id", "label": "ID"}, {"key": "store", "label": "Store"},
                             {"key": "issue", "label": "Issue"}, {"key": "age_min", "label": "Age (min)",
                                                                  "format": "number"}],
                     b.path("/data/escalations")),
    ]
    return _wrap(sid, comps, data)


def recorded_key(request: str) -> str:
    t = request.lower()
    if any(w in t for w in ("store", "stockout", "rider", "dark store")):
        return "store_health"
    if any(w in t for w in ("hour", "chart", "trend", "peak")):
        return "peak_hours"
    return "escalation_desk"
