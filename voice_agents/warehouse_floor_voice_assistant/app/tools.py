"""Tools for the floor assistant, with the operational rules enforced in code.

Rules worth noticing:
- A pick is only confirmed when the worker reads the bin's check digits (proves location).
- Picking less than asked raises a shortage exception instead of silently closing the task.
- Count adjustments above a threshold wait for a supervisor; workers can't post them alone.
- Injuries and serious incidents page the supervisor immediately, whatever the model decides.
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable

from .data import ADJUST_APPROVAL_UNITS, SITE, WORKERS
from .normalize import extract_bin

INCIDENT_TYPES = ["spill", "damaged_stock", "blocked_aisle", "equipment_fault", "injury", "near_miss", "other"]
SEVERITIES = ["low", "medium", "high"]


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOL_SCHEMAS: list[dict] = [
    {
        "name": "find_item",
        "description": "Find SKUs matching what the worker called an item (e.g. 'steel bottles', 'rice'). Use before get_stock when you only have a name.",
        "input_schema": _obj({"query": {"type": "string"}}, ["query"]),
    },
    {
        "name": "get_stock",
        "description": "On-hand quantity for a SKU, split by bin, plus whether it is below its reorder point.",
        "input_schema": _obj({"sku": {"type": "string"}}, ["sku"]),
    },
    {
        "name": "next_pick",
        "description": "The current worker's next open pick task: bin, item and quantity.",
        "input_schema": _obj({}, []),
    },
    {
        "name": "confirm_pick",
        "description": (
            "Confirm a pick task. check_digits are the two digits printed on the bin label, which the worker must "
            "read out. If picked_qty is less than the task quantity a shortage exception is raised automatically."
        ),
        "input_schema": _obj(
            {"task_id": {"type": "string"}, "picked_qty": {"type": "integer"}, "check_digits": {"type": "string"}},
            ["task_id", "picked_qty", "check_digits"],
        ),
    },
    {
        "name": "report_incident",
        "description": "Log a floor incident. Injuries and high-severity incidents page the shift supervisor.",
        "input_schema": _obj(
            {
                "type": {"type": "string", "enum": INCIDENT_TYPES},
                "location": {"type": "string", "description": "Bin or area, e.g. 'C08-02' or 'dock 3'."},
                "severity": {"type": "string", "enum": SEVERITIES},
                "description": {"type": "string"},
            },
            ["type", "location", "severity", "description"],
        ),
    },
    {
        "name": "update_incident",
        "description": "Add or correct the location of an incident already reported, e.g. after an urgent injury report.",
        "input_schema": _obj({"incident_id": {"type": "string"}, "location": {"type": "string"}}, ["incident_id", "location"]),
    },
    {
        "name": "submit_cycle_count",
        "description": "Submit a physical count for a bin. Small differences post immediately; large ones wait for supervisor approval.",
        "input_schema": _obj(
            {"bin": {"type": "string", "description": "Bin code like A12-03"}, "counted_qty": {"type": "integer"}},
            ["bin", "counted_qty"],
        ),
    },
]


class ToolError(Exception):
    pass


def _canon_bin(raw: str) -> str:
    return extract_bin(raw if raw[:1].isupper() else raw[:1].upper() + raw[1:]) or raw.upper()


def find_item(s, query: str) -> dict:
    q = query.lower().strip()
    words = [w for w in q.split() if len(w) > 2]
    hits = []
    for sku, it in s.wh.items.items():
        hay = " ".join([sku.lower(), it["name"].lower(), *it["aliases"]])
        if q == sku.lower() or any(a in q for a in it["aliases"]) or (words and all(w in hay for w in words)):
            hits.append({"sku": sku, "name": it["name"]})
    return {"matches": hits}


def get_stock(s, sku: str) -> dict:
    sku = sku.upper()
    if sku not in s.wh.items:
        raise ToolError(f"Unknown SKU {sku}. Use find_item first.")
    bins = [{"bin": b, "qty": v["qty"]} for b, v in sorted(s.wh.bins.items()) if v["sku"] == sku]
    total = sum(b["qty"] for b in bins)
    rp = s.wh.items[sku]["reorder_point"]
    return {"sku": sku, "name": s.wh.items[sku]["name"], "on_hand": total, "bins": bins,
            "reorder_point": rp, "below_reorder_point": total < rp}


def next_pick(s) -> dict:
    tasks = s.wh.picks.get(s.worker_id, [])
    open_tasks = [t for t in tasks if not t.get("done")]
    if not open_tasks:
        return {"task": None, "message": "No open picks for this worker."}
    t = open_tasks[0]
    s.current_task = t["task_id"]
    return {"task": {"task_id": t["task_id"], "bin": t["bin"], "sku": t["sku"], "item": s.wh.items[t["sku"]]["name"],
                     "qty": t["qty"]}, "remaining_after_this": len(open_tasks) - 1}


def confirm_pick(s, task_id: str, picked_qty: int, check_digits: str) -> dict:
    tasks = s.wh.picks.get(s.worker_id, [])
    t = next((t for t in tasks if t["task_id"].lower() == task_id.lower()), None)
    if t is None:
        raise ToolError(f"Task {task_id} is not assigned to this worker.")
    if t.get("done"):
        raise ToolError(f"Task {task_id} is already confirmed.")
    digits = "".join(ch for ch in check_digits if ch.isdigit())
    if digits != s.wh.bins[t["bin"]]["check"]:
        raise ToolError("Check digits don't match this bin. Ask the worker to re-read the label on the right bin.")
    if picked_qty < 0 or picked_qty > t["qty"]:
        raise ToolError(f"Picked quantity must be between 0 and {t['qty']}.")
    s.wh.bins[t["bin"]]["qty"] -= picked_qty
    t["done"] = True
    t["picked_qty"] = picked_qty
    out = {"task_id": t["task_id"], "confirmed": True, "picked_qty": picked_qty}
    if picked_qty < t["qty"]:
        exc = {"exception_id": s.wh.next_id("EX", s.wh.exceptions, 900), "task_id": t["task_id"], "type": "short_pick",
               "short_by": t["qty"] - picked_qty, "bin": t["bin"]}
        s.wh.exceptions.append(exc)
        out["shortage_exception"] = exc
        out["note"] = "Order routed to replenishment; supervisor dashboard updated."
    return out


def report_incident(s, type: str, location: str, severity: str, description: str) -> dict:
    if type not in INCIDENT_TYPES:
        raise ToolError(f"Unknown incident type {type}")
    if severity not in SEVERITIES:
        raise ToolError(f"Unknown severity {severity}")
    # Safety rule: injuries are always high severity, whatever was said.
    if type == "injury":
        severity = "high"
    inc = {"incident_id": s.wh.next_id("INC", s.wh.incidents, 4400), "site": SITE, "type": type, "location": location,
           "severity": severity, "description": description, "reported_by": s.worker_id,
           "at": datetime.now().isoformat(timespec="seconds")}
    s.wh.incidents.append(inc)
    out = dict(inc)
    if severity == "high":
        s.wh.pages.append({"to": "shift_supervisor", "incident_id": inc["incident_id"]})
        out["supervisor_paged"] = True
        if type == "injury":
            out["instruction"] = "First aider and supervisor are on the way. Don't move the injured person unless there is danger."
    if type in {"spill", "blocked_aisle"}:
        out["instruction"] = "Cone off the area until housekeeping arrives."
    return out


def update_incident(s, incident_id: str, location: str) -> dict:
    inc = next((i for i in s.wh.incidents if i["incident_id"].lower() == incident_id.lower()), None)
    if inc is None:
        raise ToolError(f"Unknown incident {incident_id}")
    inc["location"] = location
    if inc["severity"] == "high":
        s.wh.pages.append({"to": "shift_supervisor", "incident_id": inc["incident_id"], "update": "location"})
    return {"incident_id": inc["incident_id"], "location": location, "updated": True}


def submit_cycle_count(s, bin: str, counted_qty: int) -> dict:
    b = _canon_bin(bin)
    if b not in s.wh.bins:
        raise ToolError(f"Unknown bin {bin}.")
    if counted_qty < 0:
        raise ToolError("Count can't be negative.")
    system_qty = s.wh.bins[b]["qty"]
    variance = counted_qty - system_qty
    rec = {"adjustment_id": s.wh.next_id("ADJ", s.wh.adjustments, 200), "bin": b, "sku": s.wh.bins[b]["sku"],
           "system_qty": system_qty, "counted_qty": counted_qty, "variance": variance, "by": s.worker_id}
    if abs(variance) > ADJUST_APPROVAL_UNITS and not s.worker_id.startswith("S"):
        rec["status"] = "pending_supervisor_approval"
        s.wh.pages.append({"to": "shift_supervisor", "adjustment_id": rec["adjustment_id"]})
    else:
        rec["status"] = "posted"
        s.wh.bins[b]["qty"] = counted_qty
    s.wh.adjustments.append(rec)
    return rec


REGISTRY: dict[str, Callable[..., dict]] = {
    "find_item": find_item,
    "get_stock": get_stock,
    "next_pick": next_pick,
    "confirm_pick": confirm_pick,
    "report_incident": report_incident,
    "update_incident": update_incident,
    "submit_cycle_count": submit_cycle_count,
}


def run_tool(session, name: str, args: dict) -> tuple[dict, bool]:
    fn = REGISTRY.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}"}, True
    try:
        return fn(session, **args), False
    except ToolError as e:
        return {"error": str(e)}, True
    except (TypeError, KeyError) as e:
        return {"error": f"Bad arguments: {e}"}, True


def worker_name(worker_id: str) -> str:
    return WORKERS.get(worker_id, worker_id)


# Every call from a model goes through this: arguments are checked against the schema first, and a tool that fails
# on odd input returns an error to the model instead of ending the call.
from .guard import check_args as _check_args  # noqa: E402

_run_tool_unchecked = run_tool


def run_tool(s, name: str, args: dict) -> tuple[dict, bool]:  # noqa: F811
    bad = _check_args(TOOL_SCHEMAS, name, args)
    if bad:
        return {"error": bad}, True
    try:
        return _run_tool_unchecked(s, name, args)
    except Exception as e:  # noqa: BLE001
        return {"error": f"The tool couldn't use those arguments ({type(e).__name__}). Check them and try again."}, True
