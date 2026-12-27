"""ShopTrack: a customer self-service portal (order lookup, tracking, returns, address change).

Two releases ship from the same code:
- "2.4.0"     the current production build; every regression check passes
- "2.4.1-rc"  the release candidate, with four seeded regressions for the agent to find:
    1. the "Track shipment" link points to /track/undefined (404)
    2. the refund estimate ignores quantity
    3. you can return more units than you ordered
    4. valid pincodes starting with 5-8 (South India) are rejected

Run on its own:  python -m qa_regression_agent.apps.shop --release 2.4.1-rc
"""

from __future__ import annotations

import re
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

ORDERS = {
    "HR-100245": {
        "email": "asha.k@example.com",
        "status": "Shipped",
        "awb": "BLR778812345",
        "items": [
            {"sku": "KB-750", "name": "Steel water bottle 750ml", "qty": 2, "price": 899.00},
            {"sku": "TT-020", "name": "Organic green tea, 20 bags", "qty": 1, "price": 349.00},
        ],
        "address": {"line1": "Flat 4B, Lakeview Residency", "city": "Bengaluru", "pincode": "560103"},
    }
}


def money(x: float) -> str:
    return f"₹{x:,.2f}"


def create_app(release: str = "2.4.0") -> FastAPI:
    if release not in ("2.4.0", "2.4.1-rc"):
        raise ValueError("release must be 2.4.0 or 2.4.1-rc")
    rc = release == "2.4.1-rc"
    app = FastAPI(title="ShopTrack (mock)", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.release = release

    def render(request: Request, name: str, **ctx) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(request, name, {"release": release, "money": money, **ctx})

    def find(order_id: str, email: str):
        order = ORDERS.get(order_id.strip().upper())
        if order and order["email"].lower() == email.strip().lower():
            return order
        return None

    @app.get("/healthz", response_class=PlainTextResponse)
    def healthz() -> str:
        return "ok"

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        return render(request, "shop_home.html", error=None)

    @app.get("/orders/lookup", response_class=HTMLResponse)
    def lookup(request: Request, order_id: str = "", email: str = ""):
        order = find(order_id, email)
        if not order:
            return render(request, "shop_home.html", error="We couldn't find an order with that order ID and email address.")
        track_href = "/track/undefined" if rc else f"/track/{order['awb']}"
        return render(request, "shop_order.html", order=order, order_id=order_id.strip().upper(), track_href=track_href)

    @app.get("/track/{awb}", response_class=HTMLResponse)
    def track(request: Request, awb: str):
        match = next((o for o in ORDERS.values() if o["awb"] == awb), None)
        if not match:
            return HTMLResponse("<h1>404 Not Found</h1><p>The page you requested does not exist.</p>", status_code=404)
        return render(request, "shop_track.html", awb=awb)

    @app.get("/orders/{order_id}/return", response_class=HTMLResponse)
    def return_form(request: Request, order_id: str):
        order = ORDERS.get(order_id)
        if not order:
            return HTMLResponse("Order not found", status_code=404)
        return render(request, "shop_return.html", order=order, order_id=order_id, result=None, error=None, form={})

    @app.post("/orders/{order_id}/return", response_class=HTMLResponse)
    def return_estimate(request: Request, order_id: str, sku: str = Form(""), quantity: str = Form(""), reason: str = Form("")):
        order = ORDERS.get(order_id)
        if not order:
            return HTMLResponse("Order not found", status_code=404)
        form = {"sku": sku, "quantity": quantity, "reason": reason}
        item = next((i for i in order["items"] if i["sku"] == sku), None)
        error = None
        try:
            qty = int(quantity)
        except ValueError:
            qty = 0
        if not item:
            error = "Choose the item you want to return."
        elif qty < 1:
            error = "Enter a quantity of at least 1."
        elif qty > item["qty"] and not rc:
            error = f"You can't return more than you ordered ({item['qty']})."
        elif not reason:
            error = "Choose a reason for the return."
        if error:
            return render(request, "shop_return.html", order=order, order_id=order_id, result=None, error=error, form=form)
        refund = item["price"] if rc else item["price"] * qty
        return render(request, "shop_return.html", order=order, order_id=order_id, error=None, form=form,
                      result={"item": item, "qty": qty, "refund": refund})

    @app.get("/orders/{order_id}/address", response_class=HTMLResponse)
    def address_form(request: Request, order_id: str):
        order = ORDERS.get(order_id)
        if not order:
            return HTMLResponse("Order not found", status_code=404)
        return render(request, "shop_address.html", order_id=order_id, form=order["address"], saved=False, error=None)

    @app.post("/orders/{order_id}/address", response_class=HTMLResponse)
    def address_save(request: Request, order_id: str, line1: str = Form(""), city: str = Form(""), pincode: str = Form("")):
        form = {"line1": line1, "city": city, "pincode": pincode}
        pattern = r"^[1-4]\d{5}$" if rc else r"^[1-9]\d{5}$"
        if not line1.strip() or not city.strip():
            error = "Enter the address line and city."
        elif not re.match(pattern, pincode.strip()):
            error = "Invalid pincode. Enter the 6-digit PIN code of the delivery address."
        else:
            error = None
        return render(request, "shop_address.html", order_id=order_id, form=form, saved=error is None, error=error)

    return app


if __name__ == "__main__":
    import argparse

    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--release", default="2.4.1-rc", choices=["2.4.0", "2.4.1-rc"])
    ap.add_argument("--port", type=int, default=8602)
    a = ap.parse_args()
    print(f"ShopTrack {a.release} on http://127.0.0.1:{a.port}  (order HR-100245, email asha.k@example.com)")
    uvicorn.run(create_app(a.release), host="127.0.0.1", port=a.port, log_level="warning")
