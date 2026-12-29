"""Two job boards' employer portals with no posting API on the employer's plan.

- WorkNest: one long form, Save draft, a preview, then Publish job. Work mode defaults to On-site.
- HireLoop: a three-step wizard, a preview, then Publish posting. Category defaults to Engineering and
  "Hide salary from candidates" starts ticked; it limits skills to 5 and the description to 1000 characters.

Previews and public pages mark each value with data-field, so the harness can compare them to the spec.
Published jobs are listed in `app.state.published`, and on each board's own "your live jobs" page.
"""

from __future__ import annotations

import html
import secrets
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
PASSWORD = "demo-only-password"
LOGINS = {"worknest": ("wn_session", "talent.team"), "hireloop": ("hl_session", "talent.team")}
CITIES = ["Bengaluru", "Chennai", "Delhi NCR", "Hyderabad", "Mumbai", "Pune"]
MODES = ["On-site", "Hybrid", "Remote"]
TYPES = ["Full-time", "Part-time", "Contract", "Internship"]
CATEGORIES = ["Engineering", "Product Management", "Design", "Sales", "Operations"]
EXP_BANDS = ["0-2 years", "2-5 years", "5-8 years", "8-12 years", "12+ years"]
PAY_BANDS = ["₹10-20 LPA", "₹20-30 LPA", "₹30-40 LPA", "₹40-60 LPA", "₹60+ LPA"]


def _app(kind: str, title: str):
    cookie, user = LOGINS[kind]
    app = FastAPI(title=title, docs_url=None, redoc_url=None, openapi_url=None)
    sessions: dict[str, dict] = {}
    app.state.published = {}

    @app.get("/healthz", response_class=PlainTextResponse)
    def healthz() -> str:
        return "ok"

    @app.post("/login")
    async def login(request: Request):
        form = await request.form()
        if form.get("username") != user or form.get("password") != PASSWORD:
            return HTMLResponse("Invalid credentials", status_code=401)
        token = secrets.token_hex(16)
        sessions[token] = {}
        resp = RedirectResponse("/", status_code=303)
        resp.set_cookie(cookie, token, httponly=True)
        return resp

    def session(request: Request) -> dict | None:
        return sessions.get(request.cookies.get(cookie, ""))

    return app, session


def _range(lo: str, hi: str, unit: str) -> str:
    return f"{lo}-{hi} years" if unit == "years" else f"₹{lo}-{hi} LPA"


def create_worknest() -> FastAPI:
    app, session = _app("worknest", "WorkNest employer (mock)")
    app.state.drafts = {}

    def deny():
        return HTMLResponse("<h1>Sign in to WorkNest</h1>", status_code=401)

    def form_page(request, job=None, error=""):
        return TEMPLATES.TemplateResponse(request, "wn_form.html", {"j": job or {"work_mode": "On-site", "employment_type": "Full-time"},
                                                                    "cities": CITIES, "modes": MODES, "types": TYPES, "error": error},
                                          status_code=422 if error else 200)

    @app.get("/", response_class=HTMLResponse)
    @app.get("/jobs/new", response_class=HTMLResponse)
    def new(request: Request):
        return form_page(request) if session(request) is not None else deny()

    @app.get("/jobs/{jid}/edit", response_class=HTMLResponse)
    def edit(request: Request, jid: str):
        if session(request) is None:
            return deny()
        return form_page(request, app.state.drafts.get(jid))

    @app.post("/jobs/draft")
    async def draft(request: Request):
        if session(request) is None:
            return deny()
        f = {k: str(v).strip() for k, v in (await request.form()).items()}
        jid = f.pop("job_id", "") or f"J-{len(app.state.drafts) + 1}"
        errs = []
        if not f.get("title"):
            errs.append("Job title is required.")
        if len(f.get("description", "")) > 2000:
            errs.append("Description can be at most 2000 characters.")
        try:
            if int(f.get("salary_min") or 0) > int(f.get("salary_max") or 0):
                errs.append("Salary minimum is above the maximum.")
        except ValueError:
            errs.append("Salary must be whole lakhs.")
        if errs:
            return form_page(request, {**f, "job_id": jid}, " ".join(errs))
        app.state.drafts[jid] = {**f, "job_id": jid}
        return RedirectResponse(f"/jobs/{jid}/preview", status_code=303)

    def view(j: dict) -> dict:
        return {"title": j["title"], "city": j.get("city", ""), "work_mode": j.get("work_mode", ""), "employment_type": j.get("employment_type", ""),
                "experience": _range(j.get("exp_min", ""), j.get("exp_max", ""), "years"),
                "salary": _range(j.get("salary_min", ""), j.get("salary_max", ""), "lpa"),
                "skills": ", ".join(s.strip() for s in j.get("skills", "").split(",") if s.strip()),
                "description": j.get("description", ""), "apply_email": j.get("apply_email", "")}

    @app.get("/jobs/{jid}/preview", response_class=HTMLResponse)
    def preview(request: Request, jid: str):
        if session(request) is None:
            return deny()
        j = app.state.drafts.get(jid)
        if not j:
            return HTMLResponse("<main><h1>No such draft</h1></main>", status_code=404)
        return TEMPLATES.TemplateResponse(request, "wn_preview.html", {"jid": jid, "v": view(j), "public": False})

    @app.get("/jobs", response_class=HTMLResponse)
    def my_jobs(request: Request):
        if session(request) is None:
            return deny()
        items = "".join(f"<li>{html.escape(v['title'])} · {html.escape(v['city'])} · <a href='/p/{jid}'>Live</a></li>"
                        for jid, v in app.state.published.items()) or "<li>No live jobs yet.</li>"
        return HTMLResponse(f"<!doctype html><html><head><title>Your jobs - WorkNest</title></head><body><main><h1>Your live jobs</h1><ul>{items}</ul></main></body></html>")

    @app.post("/jobs/{jid}/publish")
    def publish(request: Request, jid: str):
        if session(request) is None:
            return deny()
        j = app.state.drafts.get(jid)
        if j:
            app.state.published[jid] = view(j)
        return RedirectResponse(f"/p/{jid}", status_code=303)

    @app.get("/p/{jid}", response_class=HTMLResponse)
    def public(request: Request, jid: str):
        v = app.state.published.get(jid)
        if not v:
            return HTMLResponse("<main><h1>Job not found</h1></main>", status_code=404)
        return TEMPLATES.TemplateResponse(request, "wn_preview.html", {"jid": jid, "v": v, "public": True})

    return app


def create_hireloop() -> FastAPI:
    app, session = _app("hireloop", "HireLoop employer (mock)")

    def deny():
        return HTMLResponse("<h1>Log in to HireLoop</h1>", status_code=401)

    def step(request, n: int, d: dict, error: str = ""):
        return TEMPLATES.TemplateResponse(request, "hl_step.html", {"n": n, "d": d, "error": error, "cities": CITIES, "modes": MODES,
                                                                    "cats": CATEGORIES, "exp": EXP_BANDS, "pay": PAY_BANDS},
                                          status_code=422 if error else 200)

    @app.get("/", response_class=HTMLResponse)
    @app.get("/post", response_class=HTMLResponse)
    def start(request: Request):
        s = session(request)
        if s is None:
            return deny()
        s.setdefault("draft", {"category": "Engineering", "hide_salary": "on"})
        return step(request, 1, s["draft"])

    @app.get("/post/step{n}", response_class=HTMLResponse)
    def show(request: Request, n: int):
        s = session(request)
        if s is None:
            return deny()
        return step(request, n, s.setdefault("draft", {"category": "Engineering", "hide_salary": "on"}))

    @app.post("/post/step{n}")
    async def save(request: Request, n: int):
        s = session(request)
        if s is None:
            return deny()
        d = s.setdefault("draft", {"category": "Engineering", "hide_salary": "on"})
        f = {k: str(v).strip() for k, v in (await request.form()).items()}
        if n == 2:
            d.pop("hide_salary", None)  # an unticked box sends nothing
        d.update(f)
        if n == 3:
            skills = [x.strip() for x in d.get("skills", "").split(",") if x.strip()]
            if len(skills) > 5:
                return step(request, 3, d, "Add at most 5 skills.")
            if len(d.get("description", "")) > 1000:
                return step(request, 3, d, "Description can be at most 1000 characters.")
            return RedirectResponse("/post/preview", status_code=303)
        return RedirectResponse(f"/post/step{n + 1}", status_code=303)

    def view(d: dict) -> dict:
        return {"title": d.get("title", ""), "category": d.get("category", ""), "city": d.get("city", ""), "work_mode": d.get("work_mode", ""),
                "experience": d.get("experience", ""), "salary": "Hidden" if d.get("hide_salary") else d.get("salary", ""),
                "skills": ", ".join(x.strip() for x in d.get("skills", "").split(",") if x.strip()), "description": d.get("description", "")}

    @app.get("/post/preview", response_class=HTMLResponse)
    def preview(request: Request):
        s = session(request)
        if s is None:
            return deny()
        return TEMPLATES.TemplateResponse(request, "hl_preview.html", {"v": view(s.get("draft", {})), "public": False, "hid": ""})

    @app.post("/post/publish")
    def publish(request: Request):
        s = session(request)
        if s is None:
            return deny()
        hid = f"H-{len(app.state.published) + 1}"
        app.state.published[hid] = view(s.get("draft", {}))
        s["draft"] = {"category": "Engineering", "hide_salary": "on"}
        return RedirectResponse(f"/jobs/{hid}", status_code=303)

    @app.get("/my-postings", response_class=HTMLResponse)
    def my_postings(request: Request):
        if session(request) is None:
            return deny()
        items = "".join(f"<li>{html.escape(v['title'])} · {html.escape(v['city'])} · <a href='/jobs/{hid}'>{hid}</a></li>"
                        for hid, v in app.state.published.items()) or "<li>No live postings yet.</li>"
        return HTMLResponse(f"<!doctype html><html><head><title>Your postings - HireLoop</title></head><body><main><h1>Your live postings</h1><ul>{items}</ul></main></body></html>")

    @app.get("/jobs/{hid}", response_class=HTMLResponse)
    def public(request: Request, hid: str):
        v = app.state.published.get(hid)
        if not v:
            return HTMLResponse("<main><h1>Posting not found</h1></main>", status_code=404)
        return TEMPLATES.TemplateResponse(request, "hl_preview.html", {"v": v, "public": True, "hid": hid})

    return app
