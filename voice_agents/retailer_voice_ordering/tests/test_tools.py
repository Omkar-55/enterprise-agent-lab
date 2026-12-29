from app.session import OrderCall
from app.tools import price_cart, run_tool


def test_no_order_without_confirmation():
    s = OrderCall()
    run_tool(s, "set_cart_line", {"sku": "ATT-KHT-5K", "cases": 3})
    res, err = run_tool(s, "place_order", {"confirmed": False})
    assert err and not s.books.orders


def test_credit_limit_blocks_order():
    s = OrderCall(retailer_id="R-102")  # 2,500 headroom
    run_tool(s, "set_cart_line", {"sku": "OIL-SUN-1L", "cases": 10})
    res, err = run_tool(s, "place_order", {"confirmed": True})
    assert err and "exceeds available credit" in res["error"] and not s.books.orders


def test_credit_hold_blocks_any_order():
    s = OrderCall(retailer_id="R-103")
    run_tool(s, "set_cart_line", {"sku": "ATT-KHT-5K", "cases": 2})
    assert run_tool(s, "place_order", {"confirmed": True})[1]


def test_free_case_and_percent_discount():
    s = OrderCall(retailer_id="R-104")
    run_tool(s, "set_cart_line", {"sku": "TEA-PRM-1K", "cases": 10})
    p = price_cart(s)
    assert p["lines"][0]["free_cases"] == 1 and p["discount"] == round(56400 * 0.02)


def test_stock_shortfall_backorders_and_stock_decrements():
    s = OrderCall()
    run_tool(s, "set_cart_line", {"sku": "BIS-CSH-100", "cases": 5})
    run_tool(s, "set_cart_line", {"sku": "SLT-SAG-1K", "cases": 2})
    order, err = run_tool(s, "place_order", {"confirmed": True})
    line = next(l for l in order["lines"] if l["sku"] == "BIS-CSH-100")
    assert not err and line["ships_now"] == 3 and line["backorder"] == 2
    assert s.books.items["BIS-CSH-100"]["stock"] == 0
    assert s.retailer["outstanding"] == 18000 + order["total"]


def test_minimum_order_value():
    s = OrderCall()
    run_tool(s, "set_cart_line", {"sku": "SLT-SAG-1K", "cases": 1})
    res, err = run_tool(s, "place_order", {"confirmed": True})
    assert err and "minimum" in res["error"]


def test_unknown_sku_and_zero_removes():
    s = OrderCall()
    assert run_tool(s, "set_cart_line", {"sku": "NOPE", "cases": 1})[1]
    run_tool(s, "set_cart_line", {"sku": "ATT-KHT-5K", "cases": 2})
    run_tool(s, "set_cart_line", {"sku": "ATT-KHT-5K", "cases": 0})
    assert s.cart == {}


def test_callback_never_changes_prices():
    from app.session import OrderCall
    from app.tools import run_tool
    s = OrderCall()
    run_tool(s, "set_cart_line", {"sku": "ATT-KHT-5K", "cases": 3})
    before = run_tool(s, "view_cart", {})[0]["total"]
    res, err = run_tool(s, "request_callback", {"reason": "wants 10% off", "team": "sales"})
    assert not err and res["team"] == "sales" and run_tool(s, "view_cart", {})[0]["total"] == before
    assert run_tool(s, "request_callback", {"reason": "x", "team": "ceo"})[1]
