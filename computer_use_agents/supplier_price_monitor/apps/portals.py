"""Two B2B catalogs with no price API, each behind its own sign-in and each with its own layout.

- Indus Industrial Supply: search, then a product page with a quantity-break price table.
- Saffron Bearings & Tools: search results as cards with the price, the break and stock inline.

Both have cart, basket and quote screens. The monitor never uses them; the apps record any use so a
test can prove that nothing was ordered or requested.
"""

from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .data import catalogs

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
PASSWORD = "demo-only-password"


def rupees(x: float) -> str:
    return f"₹{x:,.2f}"


def _app(title: str, cookie: str, user: str) -> tuple[FastAPI, set[str]]:
    app = FastAPI(title=title, docs_url=None, redoc_url=None, openapi_url=None)
    sessions: set[str] = set()
    app.state.cart, app.state.orders, app.state.quotes = [], [], []

    @app.get("/healthz", response_class=PlainTextResponse)
    def healthz() -> str:
        return "ok"

    @app.post("/login")
    def login(username: str = Form(""), password: str = Form("")):
        if username != user or password != PASSWORD:
            return HTMLResponse("Invalid credentials", status_code=401)
        token = secrets.token_hex(16)
        sessions.add(token)
        resp = RedirectResponse("/", status_code=303)
        resp.set_cookie(cookie, token, httponly=True)
        return resp

    return app, sessions


def _ranges(tiers: list[tuple[int, float]]) -> list[tuple[str, str]]:
    out = []
    for i, (lo, price) in enumerate(tiers):
        hi = tiers[i + 1][0] - 1 if i + 1 < len(tiers) else None
        out.append((f"{lo}-{hi}" if hi else f"{lo}+", rupees(price)))
    return out


def create_indus(products: dict | None = None) -> FastAPI:
    app, sessions = _app("Indus Industrial Supply (mock)", "indus_session", "tarang.buyer")
    products = products if products is not None else catalogs()[0]

    def authed(request: Request) -> bool:
        return request.cookies.get("indus_session") in sessions

    @app.get("/", response_class=HTMLResponse)
    @app.get("/search", response_class=HTMLResponse)
    def search(request: Request, q: str = ""):
        if not authed(request):
            return HTMLResponse("<h1>Please sign in to see trade prices</h1>", status_code=401)
        needle = q.strip().lower()
        hits = [(sku, p) for sku, p in products.items() if needle and (needle in sku.lower() or needle in p["name"].lower() or needle == p["mfr"].lower())]
        return TEMPLATES.TemplateResponse(request, "indus_search.html", {"q": q, "hits": hits})

    @app.get("/product/{sku}", response_class=HTMLResponse)
    def product(request: Request, sku: str):
        if not authed(request):
            return HTMLResponse("<h1>Please sign in to see trade prices</h1>", status_code=401)
        p = products.get(sku)
        if p is None:
            return HTMLResponse("<main><h1>Product not found</h1></main>", status_code=404)
        return TEMPLATES.TemplateResponse(request, "indus_product.html", {"sku": sku, "p": p, "ranges": _ranges(p["tiers"])})

    @app.post("/cart/add")
    def cart_add(request: Request, sku: str = Form(""), qty: int = Form(1)):
        if authed(request):
            app.state.cart.append({"sku": sku, "qty": qty})
        return RedirectResponse("/cart", status_code=303)

    @app.get("/cart", response_class=HTMLResponse)
    def cart(request: Request):
        return HTMLResponse(f"<main><h1>Cart</h1><p>{len(app.state.cart)} lines</p><form method=post action=/checkout>"
                            f"<button data-action='place-order'>Place order</button></form></main>")

    @app.post("/checkout")
    def checkout(request: Request):
        if authed(request) and app.state.cart:
            app.state.orders.append(list(app.state.cart))
        return HTMLResponse("<main><h1>Order placed</h1></main>")

    @app.post("/rfq")
    def rfq(request: Request, sku: str = Form("")):
        if authed(request):
            app.state.quotes.append(sku)
        return HTMLResponse("<main><h1>Quote request sent to your account manager</h1></main>")

    return app


def create_saffron(products: dict | None = None) -> FastAPI:
    app, sessions = _app("Saffron Bearings & Tools (mock)", "sbt_session", "procurement@tarang")
    products = products if products is not None else catalogs()[1]

    def authed(request: Request) -> bool:
        return request.cookies.get("sbt_session") in sessions

    @app.get("/", response_class=HTMLResponse)
    @app.get("/search", response_class=HTMLResponse)
    def search(request: Request, q: str = ""):
        if not authed(request):
            return HTMLResponse("<h1>Session timed out. Log in again.</h1>", status_code=401)
        needle = q.strip().lower()
        hits = [(sku, p) for sku, p in products.items() if needle and (needle in sku.lower() or needle in p["name"].lower() or needle == p["mfr"].lower())]
        cards = [{"sku": sku, "p": p, "base": rupees(p["tiers"][0][1]),
                  "breaks": [(lo, rupees(price)) for lo, price in p["tiers"][1:]]} for sku, p in hits]
        return TEMPLATES.TemplateResponse(request, "saffron_search.html", {"q": q, "cards": cards, "searched": bool(needle)})

    @app.post("/basket")
    def basket(request: Request, sku: str = Form(""), qty: int = Form(1)):
        if authed(request):
            app.state.cart.append({"sku": sku, "qty": qty})
        return HTMLResponse("<main><h1>Added to basket</h1><form method=post action=/order><button>Confirm order</button></form></main>")

    @app.post("/order")
    def order(request: Request):
        if authed(request) and app.state.cart:
            app.state.orders.append(list(app.state.cart))
        return HTMLResponse("<main><h1>Order confirmed</h1></main>")

    return app
