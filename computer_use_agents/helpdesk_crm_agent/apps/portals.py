"""Two separate web apps a support agent switches between all day: the helpdesk and the CRM.

They share no API and no single sign-on here, which is the point: the work is copying context from
one screen to another ("swivel-chair" work).
"""

from __future__ import annotations

import copy
import secrets
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .data import ACCOUNTS, PRIORITIES, QUEUES, TICKETS

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def _with_login(app: FastAPI, cookie: str, user: str) -> set[str]:
    sessions: set[str] = set()

    @app.get("/healthz", response_class=PlainTextResponse)
    def healthz() -> str:
        return "ok"

    @app.post("/login")
    def login(username: str = Form(""), password: str = Form("")):
        if username != user or password != "demo-only-password":
            return HTMLResponse("Invalid credentials", status_code=401)
        token = secrets.token_hex(16)
        sessions.add(token)
        resp = RedirectResponse("/", status_code=303)
        resp.set_cookie(cookie, token, httponly=True)
        return resp

    return sessions


def create_helpdesk() -> FastAPI:
    app = FastAPI(title="Halcyon Desk (mock)", docs_url=None, redoc_url=None, openapi_url=None)
    sessions = _with_login(app, "hd_session", "agent.l1")
    tickets = {t["id"]: {**copy.deepcopy(t), "priority": "-", "queue": "Unassigned", "status": "New", "notes": [], "replies": []} for t in TICKETS}
    app.state.tickets = tickets

    def gate(request: Request):
        return None if request.cookies.get("hd_session") in sessions else HTMLResponse("<h1>Please sign in</h1>", status_code=401)

    @app.get("/", response_class=HTMLResponse)
    @app.get("/tickets", response_class=HTMLResponse)
    def queue(request: Request):
        return gate(request) or TEMPLATES.TemplateResponse(request, "hd_queue.html", {"tickets": tickets.values()})

    @app.get("/tickets/{tid}", response_class=HTMLResponse)
    def ticket(request: Request, tid: str, saved: str = ""):
        if (blocked := gate(request)) is not None:
            return blocked
        t = tickets.get(tid)
        if not t:
            return HTMLResponse("Ticket not found", status_code=404)
        return TEMPLATES.TemplateResponse(request, "hd_ticket.html", {"t": t, "queues": QUEUES, "priorities": PRIORITIES, "saved": saved})

    @app.post("/tickets/{tid}/triage")
    def triage(request: Request, tid: str, priority: str = Form("-"), queue: str = Form("Unassigned")):
        if (blocked := gate(request)) is not None:
            return blocked
        t = tickets[tid]
        if priority not in PRIORITIES or queue not in QUEUES:
            return HTMLResponse("Invalid value", status_code=400)
        t.update(priority=priority, queue=queue, status="Open")
        return RedirectResponse(f"/tickets/{tid}?saved=triage", status_code=303)

    @app.post("/tickets/{tid}/note")
    def note(request: Request, tid: str, note: str = Form("")):
        if (blocked := gate(request)) is not None:
            return blocked
        if note.strip():
            tickets[tid]["notes"].append(note.strip())
        return RedirectResponse(f"/tickets/{tid}?saved=note", status_code=303)

    @app.post("/tickets/{tid}/reply")
    def reply(request: Request, tid: str, reply: str = Form("")):
        if (blocked := gate(request)) is not None:
            return blocked
        if reply.strip():
            tickets[tid]["replies"].append(reply.strip())
        return RedirectResponse(f"/tickets/{tid}?saved=reply", status_code=303)

    return app


def create_crm() -> FastAPI:
    app = FastAPI(title="Halcyon CRM (mock)", docs_url=None, redoc_url=None, openapi_url=None)
    sessions = _with_login(app, "crm_session", "support.reader")

    def gate(request: Request):
        return None if request.cookies.get("crm_session") in sessions else HTMLResponse("<h1>Please sign in</h1>", status_code=401)

    @app.get("/", response_class=HTMLResponse)
    @app.get("/search", response_class=HTMLResponse)
    def search(request: Request, q: str = ""):
        if (blocked := gate(request)) is not None:
            return blocked
        ql = q.strip().lower()
        hits = [a for a in ACCOUNTS if ql and (ql in a["company"].lower() or any(ql == c for c in a["contacts"]))] if ql else []
        return TEMPLATES.TemplateResponse(request, "crm_search.html", {"q": q, "hits": hits})

    @app.get("/accounts/{aid}", response_class=HTMLResponse)
    def account(request: Request, aid: str):
        if (blocked := gate(request)) is not None:
            return blocked
        a = next((a for a in ACCOUNTS if a["id"] == aid), None)
        if not a:
            return HTMLResponse("Account not found", status_code=404)
        return TEMPLATES.TemplateResponse(request, "crm_account.html", {"a": a})

    return app
