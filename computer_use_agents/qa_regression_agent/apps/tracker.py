"""Bugzy: a minimal issue tracker, so filing a bug is a browser task that can be gated and audited.

One bug is already open (BUG-101, the broken tracking link) so the agent's duplicate check has
something to find.
"""

from __future__ import annotations

import itertools
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def create_app() -> FastAPI:
    app = FastAPI(title="Bugzy (mock)", docs_url=None, redoc_url=None, openapi_url=None)
    seq = itertools.count(102)
    issues = [
        {
            "id": "BUG-101",
            "title": "[QA-TRK-03] Track shipment link returns 404",
            "priority": "P2",
            "component": "Orders",
            "status": "Open",
            "body": "Reported by support on 22 Dec. Link from order page goes to a missing page.",
        }
    ]
    app.state.issues = issues

    def render(request: Request, name: str, **ctx) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(request, name, ctx)

    @app.get("/healthz", response_class=PlainTextResponse)
    def healthz() -> str:
        return "ok"

    @app.get("/", response_class=HTMLResponse)
    @app.get("/issues", response_class=HTMLResponse)
    def list_issues(request: Request, q: str = ""):
        shown = [i for i in issues if q.lower() in (i["title"] + i["body"]).lower()] if q else issues
        return render(request, "tracker_list.html", issues=shown, q=q)

    @app.get("/issues/new", response_class=HTMLResponse)
    def new_issue(request: Request):
        return render(request, "tracker_new.html", error=None, form={})

    @app.post("/issues/new")
    def create_issue(request: Request, title: str = Form(""), priority: str = Form("P3"), component: str = Form(""), body: str = Form("")):
        if not title.strip() or not body.strip():
            return render(request, "tracker_new.html", error="Title and description are required.", form={"title": title, "body": body})
        issue = {"id": f"BUG-{next(seq)}", "title": title.strip(), "priority": priority, "component": component, "status": "Open", "body": body}
        issues.append(issue)
        return RedirectResponse(f"/issues/{issue['id']}", status_code=303)

    @app.get("/issues/{issue_id}", response_class=HTMLResponse)
    def show(request: Request, issue_id: str):
        issue = next((i for i in issues if i["id"] == issue_id), None)
        if not issue:
            return HTMLResponse("Not found", status_code=404)
        return render(request, "tracker_issue.html", issue=issue)

    return app
