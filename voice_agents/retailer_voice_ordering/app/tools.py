"""Ordering tools with the distributor's commercial rules enforced in code.

- Nothing is ordered until the cart has been read back and the owner says yes (confirmed=True).
- Credit: an order that would take the shop past its credit limit, or any order from a shop on
  credit hold, is refused with the numbers, never silently placed.
- Stock: lines beyond stock ship what's available and back-order the rest, and the owner hears that.
- Schemes (free cases, % off) are applied by the pricing code, so the agent can't invent a discount.
"""

from __future__ import annotations

from typing import Callable

from .data import CATALOG
from .parse import is_ambiguous, match_item


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOL_SCHEMAS = [
    {"name": "search_catalog", "description": "Find products matching what the shop owner said (brand, nickname, Hindi name).",
     "input_schema": _obj({"query": {"type": "string"}}, ["query"])},
    {"name": "set_cart_line", "description": "Set the number of cases for a SKU in the cart. 0 removes the line. Use SKUs from search_catalog.",
     "input_schema": _obj({"sku": {"type": "string"}, "cases": {"type": "integer"}}, ["sku", "cases"])},
    {"name": "repeat_last_order", "description": "Load the shop's previous order into the cart.", "input_schema": _obj({}, [])},
    {"name": "view_cart", "description": "Priced cart with schemes, stock shortfalls and credit headroom. Read this back before placing.",
     "input_schema": _obj({}, [])},
    {"name": "place_order",
     "description": "Place the order. Only after reading the cart total back and hearing a clear yes; set confirmed=true only then.",
     "input_schema": _obj({"confirmed": {"type": "boolean"}}, ["confirmed"])},
    {"name": "request_callback",
     "description": "Log a callback from the order desk for a complaint (late or short delivery, damaged goods), a discount "
                    "request beyond the published schemes, or when the owner wants a person.",
     "input_schema": _obj({"reason": {"type": "string"}, "team": {"type": "string", "enum": ["order_desk", "accounts", "sales"]}},
                          ["reason", "team"])},
]


class ToolError(Exception):
    pass


def search_catalog(s, query: str) -> dict:
    m = match_item(query, s.books.items)
    return {"matches": [{**x, "case_units": s.books.items[x["sku"]]["case_units"],
                         "price_per_case": s.books.items[x["sku"]]["price"]} for x in m],
            "ambiguous": is_ambiguous(m)}


def set_cart_line(s, sku: str, cases: int) -> dict:
    sku = sku.upper()
    if sku not in s.books.items:
        raise ToolError(f"Unknown SKU {sku}. Use search_catalog.")
    if cases < 0 or cases > 500:
        raise ToolError("Cases must be between 0 and 500.")
    if cases == 0:
        s.cart.pop(sku, None)
    else:
        s.cart[sku] = cases
    return view_cart(s)


def repeat_last_order(s) -> dict:
    for line in s.retailer["last_order"]:
        s.cart[line["sku"]] = line["cases"]
    return view_cart(s)


def price_cart(s) -> dict:
    items, lines, subtotal = s.books.items, [], 0
    for sku, cases in s.cart.items():
        it = items[sku]
        ship = min(cases, it["stock"])
        free = 0
        for sch in CATALOG["schemes"]:
            if sch["type"] == "free_case" and sch["sku"] == sku:
                free = (ship // sch["buy"]) * sch["free"]
                free = min(free, max(0, it["stock"] - ship))
        amount = ship * it["price"]
        subtotal += amount
        lines.append({"sku": sku, "name": it["name"], "cases": cases, "ships_now": ship, "backorder": cases - ship,
                      "free_cases": free, "price_per_case": it["price"], "amount": amount})
    discount = 0
    for sch in CATALOG["schemes"]:
        if sch["type"] == "percent_off" and subtotal >= sch["min_total"]:
            discount = round(subtotal * sch["percent"] / 100)
    total = subtotal - discount
    r = s.retailer
    headroom = r["credit_limit"] - r["outstanding"]
    return {"lines": lines, "subtotal": subtotal, "discount": discount, "total": total,
            "credit_headroom": headroom, "within_credit": (not r["credit_hold"]) and total <= headroom,
            "credit_hold": r["credit_hold"], "below_minimum": 0 < total < CATALOG["min_order_inr"],
            "schemes_available": [sch["text"] for sch in CATALOG["schemes"]]}


def view_cart(s) -> dict:
    return price_cart(s)


def place_order(s, confirmed: bool) -> dict:
    if not confirmed:
        raise ToolError("Read the cart and total back and get a clear yes first.")
    if not s.cart:
        raise ToolError("Cart is empty.")
    p = price_cart(s)
    if p["credit_hold"]:
        raise ToolError("Account is on credit hold. Don't place the order; offer to connect the accounts team.")
    if not p["within_credit"]:
        raise ToolError(f"Order total {p['total']} exceeds available credit {p['credit_headroom']}. "
                        "Ask the owner to reduce the order or clear dues first.")
    if p["below_minimum"]:
        raise ToolError(f"Below the minimum order of {CATALOG['min_order_inr']} rupees.")
    for line in p["lines"]:
        s.books.items[line["sku"]]["stock"] -= line["ships_now"] + line["free_cases"]
    order = {"order_id": f"SO-{24000 + len(s.books.orders) + 1}", "retailer_id": s.retailer_id, **p,
             "delivery": "tomorrow by 11 am" if all(l["backorder"] == 0 for l in p["lines"]) else "available items tomorrow by 11 am; back-orders within 3 days"}
    s.books.orders.append(order)
    s.retailer["outstanding"] += p["total"]
    s.cart.clear()
    s.placed = order
    return order


def request_callback(s, reason: str, team: str) -> dict:
    if team not in ("order_desk", "accounts", "sales"):
        raise ToolError("team must be order_desk, accounts or sales")
    cb = {"ref": f"CB-{5100 + len(s.callbacks) + 1}", "team": team, "reason": reason[:200], "within": "2 working hours"}
    s.callbacks.append(cb)
    return cb


REGISTRY: dict[str, Callable[..., dict]] = {"request_callback": request_callback, "search_catalog": search_catalog, "set_cart_line": set_cart_line,
                                            "repeat_last_order": repeat_last_order, "view_cart": view_cart,
                                            "place_order": place_order}


def run_tool(s, name: str, args: dict) -> tuple[dict, bool]:
    fn = REGISTRY.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}"}, True
    try:
        return fn(s, **args), False
    except ToolError as e:
        return {"error": str(e)}, True
    except (TypeError, KeyError) as e:
        return {"error": f"Bad arguments: {e}"}, True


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
