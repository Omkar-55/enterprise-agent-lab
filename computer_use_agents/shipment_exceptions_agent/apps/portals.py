"""Two carrier portals with no tracking API on the shipper's account.

- Swiftline Express: track one waybill at a time; a timeline page per shipment, with Reschedule and Change
  address actions (never used by the agent).
- Coastal Cargo: bulk tracking: paste several numbers, get one results table.
"""

from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .data import COASTAL, SWIFTLINE

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
PASSWORD = "demo-only-password"
LOGINS = {"swiftline": ("sw_session", "dispatch.desk"), "coastal": ("cc_session", "dispatch.desk")}


def _app(kind: str, title: str):
    cookie, user = LOGINS[kind]
    app = FastAPI(title=title, docs_url=None, redoc_url=None, openapi_url=None)
    sessions: set[str] = set()
    app.state.requests = []

    @app.get("/healthz", response_class=PlainTextResponse)
    def healthz() -> str:
        return "ok"

    @app.post("/login")
    async def login(request: Request):
        form = await request.form()
        if form.get("username") != user or form.get("password") != PASSWORD:
            return HTMLResponse("Invalid credentials", status_code=401)
        token = secrets.token_hex(16)
        sessions.add(token)
        resp = RedirectResponse("/", status_code=303)
        resp.set_cookie(cookie, token, httponly=True)
        return resp

    return app, lambda r: r.cookies.get(cookie) in sessions


def create_swiftline(data: dict | None = None) -> FastAPI:
    app, authed = _app("swiftline", "Swiftline Express (mock)")
    data = data if data is not None else SWIFTLINE

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request, awb: str = ""):
        if not authed(request):
            return HTMLResponse("<h1>Sign in</h1>", status_code=401)
        if awb:
            return RedirectResponse(f"/track/{awb.strip().upper()}", status_code=303)
        return TEMPLATES.TemplateResponse(request, "sw_home.html", {})

    @app.get("/track/{awb}", response_class=HTMLResponse)
    def track(request: Request, awb: str):
        if not authed(request):
            return HTMLResponse("<h1>Sign in</h1>", status_code=401)
        s = data.get(awb)
        if s is None:
            return TEMPLATES.TemplateResponse(request, "sw_track.html", {"awb": awb, "s": None}, status_code=404)
        return TEMPLATES.TemplateResponse(request, "sw_track.html", {"awb": awb, "s": s})

    @app.post("/track/{awb}/request")
    async def change(request: Request, awb: str):
        if authed(request):
            app.state.requests.append({"awb": awb, **dict(await request.form())})
        return RedirectResponse(f"/track/{awb}", status_code=303)

    return app


def create_coastal(data: dict | None = None) -> FastAPI:
    app, authed = _app("coastal", "Coastal Cargo (mock)")
    data = data if data is not None else COASTAL

    @app.get("/", response_class=HTMLResponse)
    @app.get("/bulk", response_class=HTMLResponse)
    def bulk(request: Request, numbers: str = ""):
        if not authed(request):
            return HTMLResponse("<h1>Log in to Coastal Cargo</h1>", status_code=401)
        nums = [n.strip().upper() for n in numbers.replace(",", "\n").splitlines() if n.strip()]
        rows = [(n, data.get(n)) for n in nums]
        return TEMPLATES.TemplateResponse(request, "cc_bulk.html", {"numbers": numbers, "rows": rows})

    return app
