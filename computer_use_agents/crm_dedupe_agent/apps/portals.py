"""A CRM with no merge API on this plan: accounts list, account page, and a field-by-field merge screen.

Merges change `app.state.accounts` and append to `app.state.merges`, so tests can see what was merged.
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
COOKIE, USER = "crm_session", "salesops.admin"
MERGE_FIELDS = ["name", "gstin", "domain", "phone", "city", "owner"]
LABELS = {"name": "Account name", "gstin": "GSTIN", "domain": "Website domain", "phone": "Phone", "city": "City", "owner": "Account owner"}


def create_crm(accounts: list[dict] | None = None) -> FastAPI:
    app = FastAPI(title="Pinnacle CRM (mock)", docs_url=None, redoc_url=None, openapi_url=None)
    sessions: set[str] = set()
    app.state.accounts = accounts if accounts is not None else fresh()
    app.state.merges = []

    def authed(request: Request) -> bool:
        return request.cookies.get(COOKIE) in sessions

    def get(aid: str) -> dict | None:
        return next((a for a in app.state.accounts if a["id"] == aid.strip().upper()), None)

    @app.get("/healthz", response_class=PlainTextResponse)
    def healthz() -> str:
        return "ok"

    @app.post("/login")
    async def login(request: Request):
        form = await request.form()
        if form.get("username") != USER or form.get("password") != PASSWORD:
            return HTMLResponse("Invalid credentials", status_code=401)
        token = secrets.token_hex(16)
        sessions.add(token)
        resp = RedirectResponse("/", status_code=303)
        resp.set_cookie(COOKIE, token, httponly=True)
        return resp

    @app.get("/", response_class=HTMLResponse)
    @app.get("/accounts", response_class=HTMLResponse)
    def accounts(request: Request, msg: str = ""):
        if not authed(request):
            return HTMLResponse("<h1>Sign in to Pinnacle CRM</h1>", status_code=401)
        return TEMPLATES.TemplateResponse(request, "accounts.html", {"accounts": app.state.accounts, "msg": msg})

    @app.get("/accounts/{aid}", response_class=HTMLResponse)
    def account(request: Request, aid: str, msg: str = ""):
        if not authed(request):
            return HTMLResponse("<h1>Sign in to Pinnacle CRM</h1>", status_code=401)
        a = get(aid)
        if a is None:
            return HTMLResponse("<main><h1>Account not found</h1></main>", status_code=404)
        return TEMPLATES.TemplateResponse(request, "account.html", {"a": a, "labels": LABELS, "msg": msg})

    @app.get("/merge", response_class=HTMLResponse)
    def compare(request: Request, master: str = "", other: str = ""):
        if not authed(request):
            return HTMLResponse("<h1>Sign in to Pinnacle CRM</h1>", status_code=401)
        m, o = get(master), get(other)
        if not m or not o or m is o:
            return HTMLResponse("<main><h1>Pick two different existing accounts</h1></main>", status_code=404)
        return TEMPLATES.TemplateResponse(request, "merge.html", {"m": m, "o": o, "fields": MERGE_FIELDS, "labels": LABELS})

    @app.post("/merge")
    async def merge(request: Request):
        if not authed(request):
            return HTMLResponse("<h1>Sign in to Pinnacle CRM</h1>", status_code=401)
        form = await request.form()
        m, o = get(form.get("master", "")), get(form.get("other", ""))
        if not m or not o or m is o:
            return HTMLResponse("<main><h1>Merge failed</h1></main>", status_code=400)
        for f in MERGE_FIELDS:
            if form.get(f"f_{f}") == "other":
                m[f] = o[f]
        m["open_opps"] = int(m["open_opps"]) + int(o["open_opps"])
        app.state.accounts.remove(o)
        app.state.merges.append({"master": m["id"], "other": o["id"], "choices": {f: form.get(f"f_{f}") for f in MERGE_FIELDS}})
        return RedirectResponse(f"/accounts/{m['id']}?msg=Merged {o['id']} into {m['id']}", status_code=303)

    return app
