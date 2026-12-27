"""Tiny helpers for building A2UI v1.0 messages in Python.

A2UI describes a UI as a *flat list* of components that point at each other by
id (an adjacency list), plus a JSON data model that components bind to with
``{"@path": "/json/pointer"}``. These helpers keep agent code readable; the
output is plain dicts that go straight onto the wire.

Spec: https://a2ui.org/specification/v1.0-a2ui/
"""

from __future__ import annotations

from typing import Any

VERSION = "1.0"
BASIC_CATALOG = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"
VEGA_CATALOG = "https://a2ui.org/specification/v1_0/catalogs/vegachart/catalog.json"
INSIGHTS_CATALOG = "https://github.com/enterprise-agent-lab/catalogs/insights/v1/catalog.json"


# --------------------------------------------------------------------------
# Envelopes (agent -> renderer)
# --------------------------------------------------------------------------

def create_surface(surface_id: str, components: list[dict] | None = None,
                   data_model: dict | None = None, catalog_id: str = BASIC_CATALOG,
                   send_data_model: bool = False) -> dict:
    body: dict[str, Any] = {"surfaceId": surface_id, "catalogId": catalog_id}
    if send_data_model:
        body["sendDataModel"] = True
    if components is not None:
        body["components"] = components
    if data_model is not None:
        body["dataModel"] = data_model
    return {"version": VERSION, "createSurface": body}


def update_components(surface_id: str, components: list[dict]) -> dict:
    return {"version": VERSION, "updateComponents": {"surfaceId": surface_id, "components": components}}


def update_data_model(surface_id: str, value: Any, path: str = "/") -> dict:
    return {"version": VERSION, "updateDataModel": {"surfaceId": surface_id, "path": path, "value": value}}


def delete_surface(surface_id: str) -> dict:
    return {"version": VERSION, "deleteSurface": {"surfaceId": surface_id}}


# --------------------------------------------------------------------------
# Values
# --------------------------------------------------------------------------

def path(p: str) -> dict:
    """Data binding to a JSON Pointer in the surface data model."""
    return {"@path": p}


def call(name: str, **args: Any) -> dict:
    return {"@call": name, "args": args}


def fmt(template: str) -> dict:
    """formatString: interpolate ``${/path}`` placeholders into text."""
    return call("formatString", value=template)


def required_check(p: str, message: str) -> dict:
    return {"condition": call("required", value=path(p)), "message": message}


def regex_check(p: str, pattern: str, message: str) -> dict:
    return {"condition": call("regex", value=path(p), pattern=pattern), "message": message}


def numeric_check(p: str, message: str, min: float | None = None, max: float | None = None) -> dict:
    args: dict[str, Any] = {"value": path(p)}
    if min is not None:
        args["min"] = min
    if max is not None:
        args["max"] = max
    return {"condition": {"@call": "numeric", "args": args}, "message": message}


def email_check(p: str, message: str) -> dict:
    return {"condition": call("email", value=path(p)), "message": message}


# --------------------------------------------------------------------------
# Basic catalog components
# --------------------------------------------------------------------------

def _c(cid: str, component: str, **props: Any) -> dict:
    out = {"id": cid, "component": component}
    out.update({k: v for k, v in props.items() if v is not None})
    return out


def text(cid: str, value: Any, variant: str | None = None) -> dict:
    return _c(cid, "Text", text=value, variant=variant)


def column(cid: str, children: list[str] | dict, align: str | None = None, justify: str | None = None) -> dict:
    return _c(cid, "Column", children=children, align=align, justify=justify)


def row(cid: str, children: list[str] | dict, align: str | None = None, justify: str | None = None) -> dict:
    return _c(cid, "Row", children=children, align=align, justify=justify)


def card(cid: str, child: str) -> dict:
    return _c(cid, "Card", child=child)


def divider(cid: str) -> dict:
    return _c(cid, "Divider")


def text_field(cid: str, label: str, bind: str, variant: str | None = None,
               placeholder: str | None = None, checks: list[dict] | None = None) -> dict:
    comp = _c(cid, "TextField", label=label, value=path(bind), variant=variant, placeholder=placeholder)
    if checks:
        comp["@checks"] = checks
    return comp


def date_input(cid: str, label: str, bind: str, max: str | None = None,
               checks: list[dict] | None = None) -> dict:
    comp = _c(cid, "DateTimeInput", label=label, value=path(bind), enableDate=True, max=max)
    if checks:
        comp["@checks"] = checks
    return comp


def choice(cid: str, label: str, bind: str, options: list[tuple[str, str]],
           multiple: bool = False, chips: bool = False, checks: list[dict] | None = None) -> dict:
    comp = _c(cid, "ChoicePicker", label=label, value=path(bind),
              options=[{"label": lab, "value": val} for val, lab in options],
              variant="multipleSelection" if multiple else "mutuallyExclusive",
              displayStyle="chips" if chips else None)
    if checks:
        comp["@checks"] = checks
    return comp


def checkbox(cid: str, label: str, bind: str, checks: list[dict] | None = None) -> dict:
    comp = _c(cid, "CheckBox", label=label, value=path(bind))
    if checks:
        comp["@checks"] = checks
    return comp


def button(cid: str, label_id: str, event: str, context: dict | None = None,
           variant: str | None = None, checks: list[dict] | None = None,
           user_message: str | None = None) -> dict:
    ev: dict[str, Any] = {"name": event}
    if user_message:
        ev["userMessage"] = user_message
    if context:
        ev["context"] = context
    comp = _c(cid, "Button", child=label_id, action={"event": ev}, variant=variant)
    if checks:
        comp["@checks"] = checks
    return comp


def labelled_button(cid: str, label: str, event: str, **kw: Any) -> list[dict]:
    """A Button plus its Text child (buttons take a child component id)."""
    return [button(cid, f"{cid}__label", event, **kw), text(f"{cid}__label", label)]


# --------------------------------------------------------------------------
# Other catalogs (component carries @catalogId when it differs from surface)
# --------------------------------------------------------------------------

def vega_chart(cid: str, spec: Any, height: int | None = None) -> dict:
    return _c(cid, "VegaChart", **{"@catalogId": VEGA_CATALOG}, spec=spec, height=height)


def kpi_tile(cid: str, label: Any, value: Any, delta: Any = None, trend: str | None = None) -> dict:
    return _c(cid, "KpiTile", **{"@catalogId": INSIGHTS_CATALOG}, label=label, value=value, delta=delta, trend=trend)


def data_table(cid: str, columns: list[dict], rows: Any) -> dict:
    return _c(cid, "DataTable", **{"@catalogId": INSIGHTS_CATALOG}, columns=columns, rows=rows)


def status_badge(cid: str, label: Any, tone: str = "neutral") -> dict:
    return _c(cid, "StatusBadge", **{"@catalogId": INSIGHTS_CATALOG}, label=label, tone=tone)
