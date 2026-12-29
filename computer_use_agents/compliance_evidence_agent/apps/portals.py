"""Two SaaS admin consoles whose security settings are only visible in the UI (no audit export on this plan).

- Nimbus Drive: an editable settings form (values live in fields and dropdowns), and a users table.
- Relay Chat: a read-only settings summary with an Edit screen, and a members table.

Both record any settings change in `app.state.changes`; the collector must leave it empty.
"""

from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .data import fresh

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
PASSWORD = "demo-only-password"
LOGINS = {"nimbus": ("nd_session", "audit.reader"), "relay": ("rc_session", "audit.reader")}


def _app(kind: str, title: str):
    cookie, user = LOGINS[kind]
    app = FastAPI(title=title, docs_url=None, redoc_url=None, openapi_url=None)
    sessions: set[str] = set()
    app.state.changes = []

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

    return app, lambda request: request.cookies.get(cookie) in sessions


def create_nimbus(settings: dict | None = None, users: list | None = None) -> FastAPI:
    app, authed = _app("nimbus", "Nimbus Drive admin (mock)")
    s0, u0 = fresh()["nimbus"]
    app.state.settings, app.state.users = settings or s0, users or u0

    @app.get("/", response_class=HTMLResponse)
    @app.get("/admin/security", response_class=HTMLResponse)
    def security(request: Request):
        if not authed(request):
            return HTMLResponse("<h1>Sign in</h1>", status_code=401)
        return TEMPLATES.TemplateResponse(request, "nimbus_security.html", {"s": app.state.settings})

    @app.post("/admin/security")
    async def save(request: Request):
        if authed(request):
            app.state.changes.append(dict(await request.form()))
        return RedirectResponse("/admin/security", status_code=303)

    @app.get("/admin/users", response_class=HTMLResponse)
    def users(request: Request):
        if not authed(request):
            return HTMLResponse("<h1>Sign in</h1>", status_code=401)
        return TEMPLATES.TemplateResponse(request, "nimbus_users.html", {"users": app.state.users})

    return app


def create_relay(settings: dict | None = None, members: list | None = None) -> FastAPI:
    app, authed = _app("relay", "Relay Chat admin (mock)")
    s0, m0 = fresh()["relay"]
    app.state.settings, app.state.members = settings or s0, members or m0

    @app.get("/", response_class=HTMLResponse)
    @app.get("/workspace/security", response_class=HTMLResponse)
    def security(request: Request):
        if not authed(request):
            return HTMLResponse("<h1>Log in</h1>", status_code=401)
        return TEMPLATES.TemplateResponse(request, "relay_security.html", {"s": app.state.settings, "edit": False})

    @app.get("/workspace/security/edit", response_class=HTMLResponse)
    def edit(request: Request):
        if not authed(request):
            return HTMLResponse("<h1>Log in</h1>", status_code=401)
        return TEMPLATES.TemplateResponse(request, "relay_security.html", {"s": app.state.settings, "edit": True})

    @app.post("/workspace/security")
    async def save(request: Request):
        if authed(request):
            app.state.changes.append(dict(await request.form()))
        return RedirectResponse("/workspace/security", status_code=303)

    @app.get("/workspace/members", response_class=HTMLResponse)
    def members(request: Request):
        if not authed(request):
            return HTMLResponse("<h1>Log in</h1>", status_code=401)
        return TEMPLATES.TemplateResponse(request, "relay_members.html", {"members": app.state.members})

    return app
