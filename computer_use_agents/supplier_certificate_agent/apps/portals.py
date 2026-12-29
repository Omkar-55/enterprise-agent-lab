"""Two customers' supplier portals, with no API for suppliers. Both keep the supplier's compliance documents.

- Proqura (Halvorsen Retail): a table of documents. Replace opens one form (file, number, issuer, expiry as
  YYYY-MM-DD), Upload stages the file, and a review page has "Submit to Halvorsen Retail".
- Vendorly (Orion Motors): cards. Update is a three-step wizard (file, then details with the expiry as
  DD/MM/YYYY, then a summary with "Send for approval").

A submission replaces the slot's document and marks it under review. `app.state.submissions` records every one,
so a test can see a document submitted twice. The supplier can download the file on record for each slot.
"""

from __future__ import annotations

import hashlib
import html
import secrets
from datetime import date

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

PASSWORD = "demo-only-password"
LOGINS = {"proqura": ("pq_session", "northfield.quality"), "vendorly": ("vl_session", "northfield.quality")}
E = html.escape

PROQURA_DOCS = [
    {"id": "PQ-D1", "title": "ISO 9001 certificate", "reference": "QMS-48211-R2", "issuer": "Alder Certification Services", "expires": "2026-12-31"},
    {"id": "PQ-D2", "title": "ISO 14001 certificate", "reference": "EMS-22904-R1", "issuer": "Alder Certification Services", "expires": "2027-01-20"},
    {"id": "PQ-D3", "title": "Product liability insurance", "reference": "HM-PL-77310-26", "issuer": "Harbor Mutual General Insurance", "expires": "2026-12-31"},
    {"id": "PQ-D4", "title": "REACH SVHC declaration", "reference": "ND-REACH-2512", "issuer": "Northfield Components Pvt Ltd", "expires": "2026-12-14"},
]
VENDORLY_DOCS = [
    {"id": "q", "title": "Quality certification (ISO 9001)", "reference": "QMS-48211-R2", "expires": "31/12/2026"},
    {"id": "pl", "title": "Product liability insurance", "reference": "HM-PL-77310-26", "expires": "31/12/2026"},
    {"id": "cm", "title": "Conflict minerals reporting template (CMRT)", "reference": "CMRT-2025-NF", "expires": "15/01/2027"},
    {"id": "bc", "title": "Business continuity plan", "reference": "BCP-NF-2026", "expires": "30/06/2027"},
]
STYLE = ("<style>body{font-family:system-ui,sans-serif;margin:0;background:#f4f6f8;color:#1b2430}header{padding:12px 24px;color:#fff;font-weight:600}"
         "main{max-width:900px;margin:18px auto;background:#fff;border-radius:10px;padding:18px 24px}table{border-collapse:collapse;width:100%}"
         "td,th{border-bottom:1px solid #e3e8ee;padding:8px;text-align:left;font-size:14px}label{display:block;margin-top:12px;font-size:14px}"
         "input{padding:6px;width:360px}button{margin-top:14px;padding:8px 14px;border:0;border-radius:6px;color:#fff}.err{background:#fef2f2;padding:8px}"
         ".card{border:1px solid #e3e8ee;border-radius:8px;padding:12px;margin:10px 0}dl{display:grid;grid-template-columns:220px 1fr;gap:6px}dt{font-weight:600}dd{margin:0}</style>")


def _page(title: str, brand: str, color: str, body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>{E(title)} - {brand}</title>{STYLE}</head>"
                        f"<body><header style='background:{color}'>{brand} &middot; Supplier portal</header><main>{body}</main></body></html>", status)


def _status(expires: date, today: date) -> str:
    days = (expires - today).days
    return "Expired" if days < 0 else "Expiring soon" if days <= 30 else "Valid"


def _app(kind: str, title: str):
    cookie, user = LOGINS[kind]
    app = FastAPI(title=title, docs_url=None, redoc_url=None, openapi_url=None)
    sessions: set[str] = set()
    app.state.submissions = []
    app.state.staged = {}
    app.state.files = {}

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

    def signed_in(request: Request) -> bool:
        return request.cookies.get(cookie, "") in sessions

    async def stage(form) -> tuple[str | None, str]:
        f = form.get("file")
        data = await f.read() if f is not None and hasattr(f, "read") else b""
        if not data:
            return None, "Choose a file to upload."
        if not data.startswith(b"%PDF"):
            return None, "Only PDF files are accepted."
        tok = secrets.token_hex(6)
        app.state.staged[tok] = {"name": f.filename, "data": data, "size": len(data)}
        return tok, ""

    def submit(doc: dict, staged: dict, **values) -> None:
        doc.update(values, status="Under review", file=staged["name"])
        app.state.files[doc["id"]] = staged["data"]
        app.state.submissions.append({"doc_id": doc["id"], "file": staged["name"], "sha256": hashlib.sha256(staged["data"]).hexdigest(), **values})

    return app, signed_in, stage, submit


def create_proqura(today: date = date(2026, 12, 29)) -> FastAPI:
    app, signed_in, stage, submit = _app("proqura", "Proqura supplier portal (mock)")
    docs = {d["id"]: dict(d, status="") for d in PROQURA_DOCS}
    app.state.docs = docs
    P = lambda t, b, s=200: _page(t, "Proqura", "#1d4ed8", b, s)  # noqa: E731
    deny = lambda: P("Sign in", "<h1>Sign in to Proqura</h1>", 401)  # noqa: E731

    @app.get("/", response_class=HTMLResponse)
    @app.get("/documents", response_class=HTMLResponse)
    def documents(request: Request, done: str = ""):
        if not signed_in(request):
            return deny()
        rows = "".join(
            f"<tr><td>{E(d['title'])}</td><td>{E(d['reference'])}</td><td>{E(d['issuer'])}</td><td>{d['expires']}</td>"
            f"<td>{d['status'] or _status(date.fromisoformat(d['expires']), today)}</td>"
            f"<td><a href='/documents/{d['id']}/replace' aria-label='Replace {E(d['title'])}'>Replace</a></td></tr>" for d in docs.values())
        note = f"<p role='status'>Submitted {E(docs[done]['title'])} to Halvorsen Retail for review.</p>" if done in docs else ""
        return P("Compliance documents", f"<h1>Compliance documents for Halvorsen Retail</h1>{note}<table><thead><tr><th>Document</th>"
                 f"<th>Certificate or policy number</th><th>Issued by</th><th>Valid until</th><th>Status</th><th></th></tr></thead><tbody>{rows}</tbody></table>")

    def form(d: dict, error: str = "", status: int = 200):
        err = f"<p class='err' role='alert'>{E(error)}</p>" if error else ""
        return P("Replace document", f"<h1>Replace: {E(d['title'])}</h1>{err}<p>On record: {E(d['reference'])}, valid until {d['expires']}.</p>"
                 f"<form method='post' action='/documents/{d['id']}/upload' enctype='multipart/form-data'>"
                 "<label for='file'>Certificate file (PDF)</label><input id='file' type='file' name='file' accept='application/pdf'>"
                 "<label for='ref'>Certificate or policy number</label><input id='ref' name='reference'>"
                 "<label for='issuer'>Issued by</label><input id='issuer' name='issuer'>"
                 "<label for='until'>Valid until (YYYY-MM-DD)</label><input id='until' name='valid_until'>"
                 "<br><button type='submit' style='background:#1d4ed8'>Upload</button></form>", status)

    @app.get("/documents/{doc_id}/replace", response_class=HTMLResponse)
    def replace(request: Request, doc_id: str):
        if not signed_in(request):
            return deny()
        return form(docs[doc_id]) if doc_id in docs else P("Not found", "<h1>No such document</h1>", 404)

    @app.post("/documents/{doc_id}/upload")
    async def upload(request: Request, doc_id: str):
        if not signed_in(request) or doc_id not in docs:
            return deny()
        f = await request.form()
        tok, error = await stage(f)
        vals = {k: str(f.get(k) or "").strip() for k in ("reference", "issuer", "valid_until")}
        if not error and not all(vals.values()):
            error = "Fill in the number, the issuer and the expiry date."
        if not error:
            try:
                if date.fromisoformat(vals["valid_until"]) <= today:
                    error = "The expiry date must be in the future."
            except ValueError:
                error = "Write the expiry date as YYYY-MM-DD."
        if error:
            return form(docs[doc_id], error, 422)
        app.state.staged[tok].update(vals)
        return RedirectResponse(f"/documents/{doc_id}/review?staged={tok}", status_code=303)

    @app.get("/documents/{doc_id}/review", response_class=HTMLResponse)
    def review(request: Request, doc_id: str, staged: str = ""):
        if not signed_in(request):
            return deny()
        s = app.state.staged.get(staged)
        if doc_id not in docs or s is None:
            return P("Not found", "<h1>Nothing to review</h1>", 404)
        return P("Review", f"<h1>Review before submitting</h1><dl><dt>Document</dt><dd data-field='document'>{E(docs[doc_id]['title'])}</dd>"
                 f"<dt>File</dt><dd data-field='file'>{E(s['name'])}</dd><dt>Size</dt><dd>{s['size']:,} bytes</dd>"
                 f"<dt>Certificate or policy number</dt><dd data-field='reference'>{E(s['reference'])}</dd>"
                 f"<dt>Issued by</dt><dd data-field='issuer'>{E(s['issuer'])}</dd><dt>Valid until</dt><dd data-field='valid_until'>{E(s['valid_until'])}</dd></dl>"
                 f"<form method='post' action='/documents/{doc_id}/submit'><input type='hidden' name='staged' value='{staged}'>"
                 "<button type='submit' style='background:#1d4ed8'>Submit to Halvorsen Retail</button></form>"
                 f"<p><a href='/documents/{doc_id}/replace'>Start again</a></p>")

    @app.post("/documents/{doc_id}/submit")
    async def do_submit(request: Request, doc_id: str):
        if not signed_in(request) or doc_id not in docs:
            return deny()
        s = app.state.staged.pop(str((await request.form()).get("staged", "")), None)
        if s is None:
            return P("Already submitted", "<h1>This upload was already submitted or has expired</h1><p><a href='/documents'>Back to documents</a></p>", 409)
        submit(docs[doc_id], s, reference=s["reference"], issuer=s["issuer"], expires=s["valid_until"])
        return RedirectResponse(f"/documents?done={doc_id}", status_code=303)

    @app.get("/documents/{doc_id}/file")
    def file(request: Request, doc_id: str):
        if not signed_in(request) or doc_id not in app.state.files:
            return Response(status_code=404)
        return Response(app.state.files[doc_id], media_type="application/pdf")

    return app


def create_vendorly(today: date = date(2026, 12, 29)) -> FastAPI:
    app, signed_in, stage, submit = _app("vendorly", "Vendorly supplier portal (mock)")
    docs = {d["id"]: dict(d, status="") for d in VENDORLY_DOCS}
    app.state.docs = docs
    V = lambda t, b, s=200: _page(t, "Vendorly", "#7c2d12", b, s)  # noqa: E731
    deny = lambda: V("Sign in", "<h1>Sign in to Vendorly</h1>", 401)  # noqa: E731

    def dmy(s: str) -> date:
        d, m, y = s.split("/")
        return date(int(y), int(m), int(d))

    @app.get("/", response_class=HTMLResponse)
    @app.get("/compliance", response_class=HTMLResponse)
    def compliance(request: Request, sent: str = ""):
        if not signed_in(request):
            return deny()
        cards = "".join(
            f"<section class='card' aria-label='{E(d['title'])}'><h2 style='font-size:16px;margin:0'>{E(d['title'])}</h2>"
            f"<p>Reference: {E(d['reference'])}<br>Valid until: {d['expires']}<br>"
            f"Status: {d['status'] or {'Expired': 'Expired', 'Expiring soon': 'Renewal due', 'Valid': 'Approved'}[_status(dmy(d['expires']), today)]}</p>"
            f"<a href='/compliance/{d['id']}/update' aria-label='Update {E(d['title'])}'>Update</a></section>" for d in docs.values())
        note = f"<p role='status'>{E(docs[sent]['title'])} sent to Orion Motors for approval.</p>" if sent in docs else ""
        return V("Compliance", f"<h1>Orion Motors: supplier compliance</h1>{note}{cards}")

    def step1(d: dict, error: str = "", status: int = 200):
        err = f"<p class='err' role='alert'>{E(error)}</p>" if error else ""
        return V("Update", f"<h1>Update {E(d['title'])}</h1><p>Step 1 of 3: upload the new document</p>{err}"
                 f"<form method='post' action='/compliance/{d['id']}/file' enctype='multipart/form-data'>"
                 "<label for='doc'>Document (PDF)</label><input id='doc' type='file' name='file' accept='.pdf'>"
                 "<br><button type='submit' style='background:#7c2d12'>Next</button></form>", status)

    @app.get("/compliance/{doc_id}/update", response_class=HTMLResponse)
    def update(request: Request, doc_id: str):
        if not signed_in(request):
            return deny()
        return step1(docs[doc_id]) if doc_id in docs else V("Not found", "<h1>No such requirement</h1>", 404)

    @app.post("/compliance/{doc_id}/file")
    async def file_step(request: Request, doc_id: str):
        if not signed_in(request) or doc_id not in docs:
            return deny()
        tok, error = await stage(await request.form())
        if error:
            return step1(docs[doc_id], error, 422)
        return RedirectResponse(f"/compliance/{doc_id}/details?u={tok}", status_code=303)

    def step2(doc_id: str, u: str, error: str = "", status: int = 200):
        err = f"<p class='err' role='alert'>{E(error)}</p>" if error else ""
        return V("Details", f"<h1>Update {E(docs[doc_id]['title'])}</h1><p>Step 2 of 3: document details "
                 f"(file: {E(app.state.staged[u]['name'])})</p>{err}<form method='post' action='/compliance/{doc_id}/details'>"
                 f"<input type='hidden' name='u' value='{u}'><label for='rn'>Reference number</label><input id='rn' name='reference'>"
                 "<label for='ex'>Expiry date (DD/MM/YYYY)</label><input id='ex' name='expiry'>"
                 "<br><button type='submit' style='background:#7c2d12'>Next</button></form>", status)

    @app.get("/compliance/{doc_id}/details", response_class=HTMLResponse)
    def details(request: Request, doc_id: str, u: str = ""):
        if not signed_in(request):
            return deny()
        return step2(doc_id, u) if doc_id in docs and u in app.state.staged else V("Not found", "<h1>Start again</h1>", 404)

    @app.post("/compliance/{doc_id}/details")
    async def details_post(request: Request, doc_id: str):
        if not signed_in(request) or doc_id not in docs:
            return deny()
        f = await request.form()
        u = str(f.get("u", ""))
        if u not in app.state.staged:
            return V("Not found", "<h1>Start again</h1>", 404)
        ref, exp = str(f.get("reference") or "").strip(), str(f.get("expiry") or "").strip()
        try:
            ok = dmy(exp) > today
            error = "" if ok else "The expiry date must be in the future."
        except ValueError:
            error = "Write the expiry date as DD/MM/YYYY."
        if not ref:
            error = "Enter the reference number."
        if error:
            return step2(doc_id, u, error, 422)
        app.state.staged[u].update(reference=ref, expiry=exp)
        return RedirectResponse(f"/compliance/{doc_id}/confirm?u={u}", status_code=303)

    @app.get("/compliance/{doc_id}/confirm", response_class=HTMLResponse)
    def confirm(request: Request, doc_id: str, u: str = ""):
        if not signed_in(request):
            return deny()
        s = app.state.staged.get(u)
        if doc_id not in docs or s is None or "expiry" not in s:
            return V("Not found", "<h1>Start again</h1>", 404)
        return V("Confirm", f"<h1>Update {E(docs[doc_id]['title'])}</h1><p>Step 3 of 3: check and send</p>"
                 f"<dl><dt>Requirement</dt><dd data-field='document'>{E(docs[doc_id]['title'])}</dd><dt>Document</dt><dd data-field='file'>{E(s['name'])}</dd>"
                 f"<dt>Reference number</dt><dd data-field='reference'>{E(s['reference'])}</dd><dt>Expiry date</dt><dd data-field='valid_until'>{E(s['expiry'])}</dd></dl>"
                 f"<form method='post' action='/compliance/{doc_id}/send'><input type='hidden' name='u' value='{u}'>"
                 "<button type='submit' style='background:#7c2d12'>Send for approval</button></form>")

    @app.post("/compliance/{doc_id}/send")
    async def send(request: Request, doc_id: str):
        if not signed_in(request) or doc_id not in docs:
            return deny()
        s = app.state.staged.pop(str((await request.form()).get("u", "")), None)
        if s is None:
            return V("Already sent", "<h1>This update was already sent or has expired</h1><p><a href='/compliance'>Back</a></p>", 409)
        submit(docs[doc_id], s, reference=s["reference"], expires=s["expiry"])
        docs[doc_id]["status"] = "Pending approval"
        return RedirectResponse(f"/compliance?sent={doc_id}", status_code=303)

    @app.get("/compliance/{doc_id}/document")
    def document(request: Request, doc_id: str):
        if not signed_in(request) or doc_id not in app.state.files:
            return Response(status_code=404)
        return Response(app.state.files[doc_id], media_type="application/pdf")

    return app
