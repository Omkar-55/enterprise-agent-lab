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
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.validator import SurfaceValidator, catalog_instructions

from datasets import ACTIONS, describe

MAX_REPAIRS = 2
MAX_DRAFT_CHARS = 60_000  # a draft longer than this is broken output, not a screen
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
            if len(str(raw["components_json"])) > MAX_DRAFT_CHARS:
                raise ValueError(f"the draft is over {MAX_DRAFT_CHARS:,} characters")
            comps = json.loads(raw["components_json"])
            if not isinstance(comps, list):
                raise ValueError("components_json must be a JSON array")
        except (LLMError, ValueError, KeyError, TypeError, RecursionError) as exc:
            attempts.append(Attempt(i, False, [f"Could not read the draft: {exc}"]))
            feedback = f"\n\nYour previous reply could not be parsed ({exc}). Return valid JSON."
            continue
        msgs = _wrap(surface_id, comps, data)
        errors = check(msgs, data, validator, request)
        attempts.append(Attempt(i, not errors, errors, len(comps)))
        if not errors:
            return Composition(title, msgs, attempts, "llm")
        feedback = ("\n\nYour previous draft was rejected. Fix exactly these problems and return the whole array "
                    "again:\n- " + "\n- ".join(errors[:8]))
    return Composition(title, _fallback(surface_id, data), attempts, "fallback")


def check(msgs: list[dict], data: dict, validator: SurfaceValidator, request: str = "") -> list[str]:
    probe = SurfaceValidator()
    probe._history = list(validator._history)  # dry run against current state
    errors = [e["error"]["message"] for e in probe.check(msgs)]
    comps = msgs[-1]["createSurface"]["components"]
    errors += lint_bindings(comps, data)
    errors += lint_actions(comps, data)
    errors += lint_content(comps)
    errors += lint_shape(comps)
    errors += lint_inputs_and_charts(comps)
    errors += lint_typed_figures(comps, data)
    errors += lint_invented_figures(comps, data, request)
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


def lint_actions(comps: list[dict], data: dict | None = None) -> list[str]:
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
        if name == "export_csv" and data is not None:
            ds = str((ev.get("context") or {}).get("dataset", ""))
            key = ds[len("/data/"):] if ds.startswith("/data/") else ""
            if not (key and "/" not in key and isinstance(data.get(key), list)):
                errors.append(f"Component '{c.get('id')}' exports '{ds}', which is not a list dataset under /data/.")
    return errors


MAX_COMPONENTS = 80
MAX_DEPTH = 12
IMAGE_OK = re.compile(r"^data:image/(png|jpeg|gif|webp);base64,")  # no remote images: they can track who opened it
MARKUP = re.compile(r"<\s*/?\s*[a-z!][^>]*>|javascript:|on[a-z]+\s*=", re.I)
URL = re.compile(r"(https?://|www\.)\S+", re.I)
INPUTS = {"TextField", "DateTimeInput", "ChoicePicker", "CheckBox", "Slider"}


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for k, v in node.items():
            if k not in ("@path", "@catalogId", "id", "component"):
                yield from _strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v)


def lint_content(comps: list[dict]) -> list[str]:
    """Typed text may not carry markup, scripts or links, and images may not load from outside.

    The renderer escapes text anyway; this gate stops a draft before it gets that far, so a model that
    was talked into adding a phishing link or a tracking pixel is caught and repaired, not just neutered.
    """
    errors = []
    for c in comps:
        if not isinstance(c, dict):
            continue
        cid = c.get("id", "?")
        if c.get("component") == "Image":
            url = c.get("url")
            if isinstance(url, str) and not IMAGE_OK.match(url):
                errors.append(f"Image '{cid}' loads '{url[:60]}'; only inline data images are allowed.")
            continue
        for text in _strings({k: v for k, v in c.items() if k != "action"}):
            if MARKUP.search(text):
                errors.append(f"Component '{cid}' contains markup or script; text must be plain Markdown.")
                break
            if URL.search(text):
                errors.append(f"Component '{cid}' contains a link; workspaces may not point outside the app.")
                break
    return errors


def lint_shape(comps: list[dict]) -> list[str]:
    errors = []
    if len(comps) > MAX_COMPONENTS:
        errors.append(f"The draft has {len(comps)} components; the limit is {MAX_COMPONENTS}.")
    by_id = {c.get("id"): c for c in comps if isinstance(c, dict)}

    def kids(c):
        ch = c.get("children")
        out = list(ch) if isinstance(ch, list) else ([ch["componentId"]] if isinstance(ch, dict) else [])
        out += [c[k] for k in ("child",) if isinstance(c.get(k), str)]
        out += [t.get("child") for t in c.get("tabs", []) if isinstance(t, dict)]
        return [k for k in out if isinstance(k, str)]

    def depth(cid, path):
        if cid in path:
            return 10 ** 6  # a cycle; the validator names it
        c = by_id.get(cid)
        return 1 + max((depth(k, path | {cid}) for k in kids(c)), default=0) if c else 0

    d = depth("root", frozenset())
    if MAX_DEPTH < d < 10 ** 6:
        errors.append(f"The layout nests {d} levels deep; the limit is {MAX_DEPTH}.")
    return errors


def lint_inputs_and_charts(comps: list[dict]) -> list[str]:
    errors = []
    for c in comps:
        if not isinstance(c, dict):
            continue
        cid, kind = c.get("id", "?"), c.get("component")
        if kind in INPUTS:
            v = c.get("value")
            if isinstance(v, dict) and isinstance(v.get("@path"), str) and not v["@path"].startswith(INPUT_PREFIX):
                errors.append(f"Input '{cid}' writes to {v['@path']}; inputs may only write under {INPUT_PREFIX}.")
        if kind == "VegaChart":
            spec = c.get("spec")
            if not (isinstance(spec, dict) and str(spec.get("@path", "")).startswith("/data/charts/")):
                errors.append(f"Chart '{cid}' must bind its spec to a ready-made chart under /data/charts/.")
    return errors


def _figures(data) -> set[str]:
    out: set[str] = set()

    def walk(v):
        if isinstance(v, bool):
            return
        if isinstance(v, (int, float)) and abs(v) >= 100:
            out.update({f"{v:,}".rstrip("0").rstrip(".") if isinstance(v, float) else f"{v:,}", str(v)})
        elif isinstance(v, str) and re.fullmatch(r"[\d,]{3,}(\.\d+)?%?", v):
            out.add(v)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)

    walk({k: v for k, v in data.items() if k != "charts"})
    return out


def lint_typed_figures(comps: list[dict], data: dict) -> list[str]:
    """Numbers from the data must be bound, not typed, or the screen goes stale on the next refresh."""
    figs = _figures(data)
    errors = []
    for c in comps:
        if not isinstance(c, dict):
            continue
        for text in _strings(c):
            hit = next((n for n in re.findall(r"\d[\d,]*(?:\.\d+)?%?", text) if n in figs), None)
            if hit:
                errors.append(f"Component '{c.get('id')}' types {hit} from the data; bind it with @path instead.")
                break
    return errors


def lint_invented_figures(comps: list[dict], data: dict, request: str) -> list[str]:
    """A figure typed into the screen that is neither in the data nor in the request was made up by the model.
    Small whole numbers are left alone (captions like "Top 5", "every 15 min", "24x7"); a figure with three or
    more digits, a decimal point or a thousands comma must be bound or asked for."""
    figs = _figures(data) | {n for n in re.findall(r"\d[\d,]*(?:\.\d+)?", request)}
    for c in comps:
        if not isinstance(c, dict):
            continue
        for text in _strings(c):
            if text.startswith("data:"):
                continue
            for n in re.findall(r"\d+(?:,\d+)*(?:\.\d+)?", text):
                big = len(n.replace(",", "").split(".")[0]) >= 3 or "." in n or "," in n
                if big and n not in figs and n.rstrip("%") not in figs:
                    return [f"Component '{c.get('id')}' types {n}, which is in neither the data nor the request; "
                            "bind figures with @path instead."]
    return []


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
