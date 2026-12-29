"""Three web apps with no provisioning API on the plan Orbis Freight pays for.

- PeopleDesk (HR): employee directory and today's joiner / mover / leaver events. Read-only login.
- Ledgerly (finance): admin user list; invite, change role and deactivate on separate screens.
- Tracklane (projects): one members page with an add form and an inline role form per member.

Both SaaS consoles keep a change log in `app.state.log`, so tests can see exactly what was changed.
"""

from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .data import EMPLOYEES, EVENTS, LEDGERLY_ROLES, TRACKLANE_ROLES, fresh

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
PASSWORD = "demo-only-password"
LOGINS = {"peopledesk": ("pd_session", "it.automation"), "ledgerly": ("lg_session", "it.admin"),
          "tracklane": ("tl_session", "it.admin")}


def _app(kind: str, title: str) -> tuple[FastAPI, callable]:
    cookie, user = LOGINS[kind]
    app = FastAPI(title=title, docs_url=None, redoc_url=None, openapi_url=None)
    sessions: set[str] = set()
    app.state.log = []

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

    def authed(request: Request) -> bool:
        return request.cookies.get(cookie) in sessions

    return app, authed


def create_peopledesk() -> FastAPI:
    app, authed = _app("peopledesk", "PeopleDesk (mock)")

    @app.get("/", response_class=HTMLResponse)
    @app.get("/lifecycle", response_class=HTMLResponse)
    def lifecycle(request: Request):
        if not authed(request):
            return HTMLResponse("<h1>Sign in to PeopleDesk</h1>", status_code=401)
        return TEMPLATES.TemplateResponse(request, "pd_lifecycle.html", {"events": EVENTS})

    @app.get("/directory", response_class=HTMLResponse)
    def directory(request: Request):
        if not authed(request):
            return HTMLResponse("<h1>Sign in to PeopleDesk</h1>", status_code=401)
        return TEMPLATES.TemplateResponse(request, "pd_directory.html", {"people": EMPLOYEES})

    return app


def create_ledgerly(users: list[dict] | None = None) -> FastAPI:
    app, authed = _app("ledgerly", "Ledgerly (mock)")
    app.state.users = users if users is not None else fresh()["ledgerly"]

    def find(email: str) -> dict | None:
        return next((u for u in app.state.users if u["email"].lower() == email.strip().lower()), None)

    def deny() -> HTMLResponse:
        return HTMLResponse("<h1>Your session has expired</h1>", status_code=401)

    @app.get("/", response_class=HTMLResponse)
    @app.get("/admin/users", response_class=HTMLResponse)
    def users(request: Request, msg: str = ""):
        if not authed(request):
            return deny()
        rows = [{"id": i, **u} for i, u in enumerate(app.state.users)]
        return TEMPLATES.TemplateResponse(request, "lg_users.html", {"users": rows, "msg": msg})

    @app.get("/admin/users/new", response_class=HTMLResponse)
    def new(request: Request):
        if not authed(request):
            return deny()
        return TEMPLATES.TemplateResponse(request, "lg_new.html", {"roles": LEDGERLY_ROLES, "error": ""})

    @app.post("/admin/users", response_class=HTMLResponse)
    def invite(request: Request, full_name: str = Form(""), email: str = Form(""), role: str = Form("")):
        if not authed(request):
            return deny()
        if not full_name.strip() or "@" not in email or role not in LEDGERLY_ROLES:
            return TEMPLATES.TemplateResponse(request, "lg_new.html", {"roles": LEDGERLY_ROLES, "error": "Name, a valid email and a role are required."}, status_code=422)
        if find(email):
            return TEMPLATES.TemplateResponse(request, "lg_new.html", {"roles": LEDGERLY_ROLES, "error": f"{email} already has an account."}, status_code=409)
        app.state.users.append({"name": full_name.strip(), "email": email.strip().lower(), "role": role, "status": "Invited"})
        app.state.log.append(("invite", email.strip().lower(), role))
        return RedirectResponse(f"/admin/users?msg=Invitation sent to {email.strip().lower()}", status_code=303)

    @app.get("/admin/users/{uid}", response_class=HTMLResponse)
    def edit(request: Request, uid: int):
        if not authed(request):
            return deny()
        if not 0 <= uid < len(app.state.users):
            return HTMLResponse("<main><h1>User not found</h1></main>", status_code=404)
        return TEMPLATES.TemplateResponse(request, "lg_edit.html", {"u": {"id": uid, **app.state.users[uid]}, "roles": LEDGERLY_ROLES})

    @app.post("/admin/users/{uid}/role")
    def set_role(request: Request, uid: int, email: str = Form(""), role: str = Form("")):
        if not authed(request):
            return deny()
        u = app.state.users[uid]
        if role in LEDGERLY_ROLES and u["email"] == email.strip().lower():
            u["role"] = role
            app.state.log.append(("set_role", u["email"], role))
        return RedirectResponse(f"/admin/users?msg=Role updated for {u['email']}", status_code=303)

    @app.post("/admin/users/{uid}/deactivate")
    def deactivate(request: Request, uid: int, email: str = Form("")):
        if not authed(request):
            return deny()
        u = app.state.users[uid]
        if u["email"] == email.strip().lower():
            u["status"] = "Deactivated"
            app.state.log.append(("deactivate", u["email"], None))
        return RedirectResponse(f"/admin/users?msg=Deactivated {u['email']}", status_code=303)

    return app


def create_tracklane(members: list[dict] | None = None) -> FastAPI:
    app, authed = _app("tracklane", "Tracklane (mock)")
    app.state.members = members if members is not None else fresh()["tracklane"]

    def find(email: str) -> dict | None:
        return next((m for m in app.state.members if m["email"].lower() == email.strip().lower()), None)

    def page(request: Request, msg: str = "", status: int = 200):
        return TEMPLATES.TemplateResponse(request, "tl_members.html", {"members": app.state.members, "roles": TRACKLANE_ROLES, "msg": msg},
                                          status_code=status)

    @app.get("/", response_class=HTMLResponse)
    @app.get("/settings/members", response_class=HTMLResponse)
    def members(request: Request, msg: str = ""):
        if not authed(request):
            return HTMLResponse("<h1>Log in to Tracklane</h1>", status_code=401)
        return page(request, msg)

    @app.post("/settings/members")
    def add(request: Request, email: str = Form(""), role: str = Form("")):
        if not authed(request):
            return HTMLResponse("<h1>Log in to Tracklane</h1>", status_code=401)
        email = email.strip().lower()
        if "@" not in email or role not in TRACKLANE_ROLES:
            return page(request, "Enter an email address and pick a role.", 422)
        if find(email):
            return page(request, f"{email} is already a member.", 409)
        app.state.members.append({"email": email, "role": role})
        app.state.log.append(("invite", email, role))
        return RedirectResponse(f"/settings/members?msg=Added {email} as {role}", status_code=303)

    @app.post("/settings/members/role")
    def role(request: Request, email: str = Form(""), role: str = Form("")):
        if not authed(request):
            return HTMLResponse("<h1>Log in to Tracklane</h1>", status_code=401)
        m = find(email)
        if m and role in TRACKLANE_ROLES:
            m["role"] = role
            app.state.log.append(("set_role", m["email"], role))
        return RedirectResponse(f"/settings/members?msg=Updated {email}", status_code=303)

    @app.post("/settings/members/remove")
    def remove(request: Request, email: str = Form("")):
        if not authed(request):
            return HTMLResponse("<h1>Log in to Tracklane</h1>", status_code=401)
        m = find(email)
        if m:
            app.state.members.remove(m)
            app.state.log.append(("deactivate", m["email"], None))
        return RedirectResponse(f"/settings/members?msg=Removed {email}", status_code=303)

    return app
