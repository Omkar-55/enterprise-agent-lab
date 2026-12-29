"""Two health insurers' provider portals, with no claim-status API for this clinic (fictional plans and patients).

- Meridian Health Plan: search one claim at a time by member ID and date of service. A claim waiting for records
  has an upload form ("Send documents"); a sent upload moves the claim to "In review".
- Unity Care: a claims list for a date range, then a detail page per claim.

Status codes follow the claim adjustment reason codes payers send (CO-16, CO-197, CO-29...). `app.state.uploads`
records each upload, so a test can see what reached the payer and how often.
"""

from __future__ import annotations

import hashlib
import html
import secrets

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse

PASSWORD = "demo-only-password"
LOGINS = {"meridian": ("mh_session", "lakeshore.billing"), "unity": ("uc_session", "lakeshore.billing")}
E = html.escape
MERIDIAN = {  # (member, dos) -> claim
    ("MHP-883104", "02/12/2026"): {"claim_no": "MH26-118204", "status": "Paid", "paid": 2600, "code": "", "remark": ""},
    ("MHP-771920", "03/12/2026"): {"claim_no": "MH26-118391", "status": "Paid", "paid": 1900, "code": "CO-45",
                                   "remark": "Charge exceeds fee schedule"},
    ("MHP-650233", "05/12/2026"): {"claim_no": "MH26-118577", "status": "Denied", "paid": 0, "code": "CO-197",
                                   "remark": "Precertification/authorization absent"},
    ("MHP-918877", "08/12/2026"): {"claim_no": "MH26-119042", "status": "Pending - records requested", "paid": 0, "code": "N706",
                                   "remark": "Missing documentation: treatment notes for the date of service"},
    # MHP-402115 on 09/12/2026: never received
}
UNITY = [
    {"claim_no": "UC-5503921", "member": "UCP-20931", "dos": "01/12/2026", "status": "Paid", "paid": 2700, "code": "", "remark": ""},
    {"claim_no": "UC-5504410", "member": "UCP-31877", "dos": "04/12/2026", "status": "Denied", "paid": 0, "code": "CO-16",
     "remark": "Claim lacks information: rendering provider ID missing"},
    {"claim_no": "UC-5504988", "member": "UCP-44102", "dos": "06/12/2026", "status": "In process", "paid": 0, "code": "", "remark": ""},
    {"claim_no": "UC-5505316", "member": "UCP-58840", "dos": "10/12/2026", "status": "Denied", "paid": 0, "code": "CO-29",
     "remark": "The time limit for filing has expired"},
    {"claim_no": "UC-5505501", "member": "UCP-61200", "dos": "11/12/2026", "status": "Paid", "paid": 1800, "code": "", "remark": ""},
]
STYLE = ("<style>body{font-family:system-ui,sans-serif;margin:0;background:#f5f7fa;color:#1c2530}header{padding:12px 24px;color:#fff;font-weight:600}"
         "main{max-width:920px;margin:18px auto;background:#fff;border-radius:10px;padding:18px 24px}table{border-collapse:collapse;width:100%}"
         "td,th{border-bottom:1px solid #e4e8ee;padding:7px;text-align:left;font-size:14px}label{display:block;margin-top:12px}input{padding:6px;width:300px}"
         "dl{display:grid;grid-template-columns:200px 1fr;gap:6px}dt{font-weight:600}dd{margin:0}button{margin-top:12px;padding:7px 13px;border:0;border-radius:6px;color:#fff}"
         ".err{background:#fef2f2;padding:8px}.ok{background:#ecfdf5;padding:8px}</style>")


def _page(title: str, brand: str, color: str, body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>{E(title)} - {brand}</title>{STYLE}</head>"
                        f"<body><header style='background:{color}'>{brand} &middot; Provider portal</header><main>{body}</main></body></html>", status)


def _app(kind: str, title: str):
    cookie, user = LOGINS[kind]
    app = FastAPI(title=title, docs_url=None, redoc_url=None, openapi_url=None)
    sessions: set[str] = set()
    app.state.uploads = []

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

    return app, lambda request: request.cookies.get(cookie, "") in sessions


def _claim_dl(c: dict) -> str:
    return (f"<dl><dt>Claim number</dt><dd>{c['claim_no']}</dd><dt>Status</dt><dd>{E(c['status'])}</dd>"
            f"<dt>Paid amount</dt><dd>₹{c['paid']:,}</dd><dt>Reason code</dt><dd>{E(c['code']) or '-'}</dd>"
            f"<dt>Remark</dt><dd>{E(c['remark']) or '-'}</dd></dl>")


def create_meridian() -> FastAPI:
    app, signed_in = _app("meridian", "Meridian Health Plan provider portal (mock)")
    claims = {k: dict(v) for k, v in MERIDIAN.items()}
    app.state.claims = claims
    M = lambda t, b, s=200: _page(t, "Meridian Health Plan", "#0e7490", b, s)  # noqa: E731
    deny = lambda: M("Sign in", "<h1>Sign in to Meridian</h1>", 401)  # noqa: E731
    form = ("<form method='get' action='/claims/search'><label for='member'>Member ID</label><input id='member' name='member'>"
            "<label for='dos'>Date of service (DD/MM/YYYY)</label><input id='dos' name='dos'>"
            "<br><button type='submit' style='background:#0e7490'>Check claim status</button></form>")

    @app.get("/", response_class=HTMLResponse)
    @app.get("/claims", response_class=HTMLResponse)
    def home(request: Request):
        return M("Claim status", f"<h1>Claim status</h1>{form}") if signed_in(request) else deny()

    @app.get("/claims/search", response_class=HTMLResponse)
    def search(request: Request, member: str = "", dos: str = "", sent: str = ""):
        if not signed_in(request):
            return deny()
        c = claims.get((member.strip().upper(), dos.strip()))
        if c is None:
            return M("Claim status", f"<h1>Claim status</h1><p class='err' role='alert'>No claim found for member {E(member)} on {E(dos)}.</p>{form}")
        note = "<p class='ok' role='status'>Documents received. The claim is back in review.</p>" if sent else ""
        upload = ""
        if c["status"].startswith("Pending - records"):
            upload = (f"<h2 style='font-size:16px'>Send the requested documents</h2><form method='post' action='/claims/{c['claim_no']}/documents' "
                      "enctype='multipart/form-data'><input type='hidden' name='member' value='" + E(member) + "'><input type='hidden' name='dos' value='"
                      + E(dos) + "'><label for='doc'>Medical records (PDF)</label><input id='doc' type='file' name='file' accept='application/pdf'>"
                      "<br><button type='submit' style='background:#0e7490'>Send documents</button></form>")
        return M("Claim status", f"<h1>Claim {c['claim_no']}</h1>{note}<p>Member {E(member)} &middot; Date of service {E(dos)}</p>{_claim_dl(c)}{upload}"
                 "<p><a href='/claims'>New search</a></p>")

    @app.post("/claims/{claim_no}/documents")
    async def documents(request: Request, claim_no: str):
        if not signed_in(request):
            return deny()
        f = await request.form()
        c = next((c for c in claims.values() if c["claim_no"] == claim_no), None)
        up = f.get("file")
        data = await up.read() if up is not None and hasattr(up, "read") else b""
        if c is None or not data.startswith(b"%PDF"):
            return M("Upload failed", "<h1>Attach the records as a PDF</h1>", 422)
        app.state.uploads.append({"claim_no": claim_no, "file": up.filename, "sha256": hashlib.sha256(data).hexdigest()})
        c.update(status="In review", code="", remark="Documents received")
        return RedirectResponse(f"/claims/search?member={f.get('member')}&dos={f.get('dos')}&sent=1", status_code=303)

    return app


def create_unity() -> FastAPI:
    app, signed_in = _app("unity", "Unity Care provider portal (mock)")
    app.state.claims = [dict(c) for c in UNITY]
    U = lambda t, b, s=200: _page(t, "Unity Care", "#9d174d", b, s)  # noqa: E731
    deny = lambda: U("Sign in", "<h1>Sign in to Unity Care</h1>", 401)  # noqa: E731

    @app.get("/", response_class=HTMLResponse)
    @app.get("/claims", response_class=HTMLResponse)
    def claims_list(request: Request):
        if not signed_in(request):
            return deny()
        rows = "".join(f"<tr><td>{c['claim_no']}</td><td>{c['member']}</td><td>{c['dos']}</td><td>{E(c['status'])}</td>"
                       f"<td><a href='/claims/{c['claim_no']}' aria-label='Open {c['claim_no']}'>Open</a></td></tr>" for c in app.state.claims)
        return U("Claims", "<h1>Submitted claims, December 2026</h1><table><thead><tr><th>Claim</th><th>Member</th><th>Date of service</th>"
                 f"<th>Status</th><th></th></tr></thead><tbody>{rows}</tbody></table>")

    @app.get("/claims/{claim_no}", response_class=HTMLResponse)
    def detail(request: Request, claim_no: str):
        if not signed_in(request):
            return deny()
        c = next((c for c in app.state.claims if c["claim_no"] == claim_no), None)
        if c is None:
            return U("Not found", "<h1>No such claim</h1>", 404)
        return U(claim_no, f"<h1>Claim {claim_no}</h1><p>Member {c['member']} &middot; Date of service {c['dos']}</p>{_claim_dl(c)}"
                 "<p><a href='/claims'>All claims</a></p>")

    return app
